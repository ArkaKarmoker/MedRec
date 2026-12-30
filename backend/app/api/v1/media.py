from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import enforce_ai_quota, get_current_user, rate_limit, verify_csrf
from app.core.database import get_db
from app.models.user import User
from app.services.vision import scan_medicine_image
from app.services.voice import transcribe_audio

router = APIRouter(prefix="/media", tags=["media"])

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
MAX_AUDIO_BYTES = 12 * 1024 * 1024  # 12 MB
CHUNK_SIZE = 64 * 1024  # 64 KB bounded streaming read


async def _read_upload_bounded(file: UploadFile, max_bytes: int, label: str) -> bytes:
    """Read uploaded file in chunks and abort immediately with 413 if it exceeds max_bytes."""
    buf = bytearray()
    while True:
        chunk = await file.read(CHUNK_SIZE)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"{label} exceeds the maximum allowed size ({max_bytes // (1024 * 1024)} MB).",
            )
    if not buf:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{label} cannot be empty.",
        )
    return bytes(buf)


def _detect_image_magic(data: bytes) -> str | None:
    """Verify real image signature bytes so spoofed Content-Type payloads are rejected."""
    if len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in {b"heic", b"heix", b"hevc", b"mif1", b"msf1"}:
        return "image/heic"
    return None


def _is_valid_audio_magic(data: bytes) -> bool:
    """Verify common audio container signatures (WebM/Matroska, OGG, WAV, MP3, FLAC, MP4/M4A)."""
    if len(data) < 12:
        return False
    if data[:4] == b"\x1a\x45\xdf\xa3":  # WebM / Matroska
        return True
    if data[:4] == b"OggS":  # OGG / Opus
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":  # WAV
        return True
    if data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):  # MP3
        return True
    if data[:4] == b"fLaC":  # FLAC
        return True
    if data[4:8] == b"ftyp":  # MP4 / M4A / AAC container
        return True
    return False


@router.post(
    "/scan-image",
    dependencies=[
        Depends(verify_csrf),
        Depends(rate_limit("media_vision", 15, 300)),
        Depends(enforce_ai_quota("vision")),
    ],
)
async def api_scan_medicine_image(
    file: UploadFile = File(...),
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Scan a medicine strip, box, or prescription image using Gemini Vision + MedEx DB lookup."""
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported image format. Upload JPEG, PNG, or WebP.",
        )

    image_bytes = await _read_upload_bounded(file, MAX_IMAGE_BYTES, "Image")
    detected_mime = _detect_image_magic(image_bytes)
    if not detected_mime:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted image file. Please upload a valid JPEG, PNG, or WebP.",
        )

    try:
        return await scan_medicine_image(db=db, image_bytes=image_bytes, mime_type=detected_mime)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Vision scan unavailable: {exc}",
        ) from exc


@router.post(
    "/transcribe",
    dependencies=[
        Depends(verify_csrf),
        Depends(rate_limit("media_voice", 20, 300)),
        Depends(enforce_ai_quota("voice")),
    ],
)
async def api_transcribe_voice(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    _user: User = Depends(get_current_user),
) -> dict:
    """Transcribe Bangla, Banglish, or English voice audio using Groq Whisper."""
    audio_bytes = await _read_upload_bounded(file, MAX_AUDIO_BYTES, "Audio clip")
    if not _is_valid_audio_magic(audio_bytes):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or unsupported audio file format.",
        )

    try:
        return await transcribe_audio(
            audio_bytes=audio_bytes,
            filename=file.filename or "voice.webm",
            content_type=file.content_type or "audio/webm",
            language=language,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Voice transcription unavailable: {exc}",
        ) from exc
