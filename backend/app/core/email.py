import asyncio
import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


async def send_otp_email(recipient: str, otp: str) -> bool:
    """Send password reset OTP via Resend API (preferred) or Gmail SMTP fallback."""
    settings = get_settings()
    subject = "MedRec — Your Password Reset Code"
    html_body = f"""
    <div style="font-family: Inter, -apple-system, sans-serif; max-width: 480px; margin: 0 auto; padding: 24px;">
      <h2 style="color: #0f766e; margin-bottom: 12px;">MedRec Password Reset</h2>
      <p style="color: #334155;">Use the verification code below to reset your password. This code expires in <strong>5 minutes</strong>.</p>
      <div style="background: #f1f5f9; border-radius: 12px; padding: 18px; text-align: center; font-size: 30px; font-weight: 700; letter-spacing: 8px; color: #0f172a; margin: 20px 0;">
        {otp}
      </div>
      <p style="color: #64748b; font-size: 13px;">If you did not request a password reset, you can safely ignore this email.</p>
    </div>
    """
    text_body = f"Your MedRec password reset code is: {otp}. It is valid for 5 minutes."

    # 1. Resend API (modern production standard)
    if settings.resend_api_key:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {settings.resend_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": settings.email_from,
                        "to": [recipient],
                        "subject": subject,
                        "html": html_body,
                        "text": text_body,
                    },
                )
                if resp.status_code in (200, 201):
                    return True
                logger.warning("Resend returned %s: %s", resp.status_code, resp.text)
        except Exception as exc:
            logger.warning("Resend email delivery failed: %s", exc)

    # 2. Gmail SMTP fallback (reuses existing credentials)
    if settings.email_host_user and settings.email_host_password:
        def _send_smtp() -> bool:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = settings.email_host_user
            msg["To"] = recipient
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")
            with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as smtp:
                smtp.starttls()
                smtp.login(settings.email_host_user, settings.email_host_password)
                smtp.send_message(msg)
            return True

        try:
            return await asyncio.to_thread(_send_smtp)
        except Exception as exc:
            logger.warning("SMTP email delivery failed: %s", exc)

    # 3. Dev fallback log (never log in production)
    if not settings.is_production:
        logger.info("[DEV EMAIL] OTP generated for %s (delivery provider unavailable).", recipient)
        return True
    return False
