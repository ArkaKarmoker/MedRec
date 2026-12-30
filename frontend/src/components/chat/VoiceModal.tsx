"use client";

import React, { useEffect, useRef, useState } from "react";
import { Check, Loader2, Mic, Square, X } from "lucide-react";
import { medicinesApi } from "@/lib/api";
import type { LanguagePref } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface VoiceModalProps {
  open: boolean;
  language: LanguagePref;
  onClose: () => void;
  onConfirm: (transcript: string) => void;
}

export function VoiceModal({ open, language, onClose, onConfirm }: VoiceModalProps) {
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [volume, setVolume] = useState(0);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);

  const stopHardware = () => {
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    setVolume(0);
  };

  const startRecording = async () => {
    setError(null);
    setTranscript("");
    chunksRef.current = [];
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      const ctx = new AudioContext();
      audioCtxRef.current = ctx;
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const arr = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteTimeDomainData(arr);
        let sum = 0;
        for (let i = 0; i < arr.length; i++) {
          const v = (arr[i] - 128) / 128;
          sum += v * v;
        }
        setVolume(Math.min(Math.sqrt(sum / arr.length) * 4, 1));
        rafRef.current = requestAnimationFrame(tick);
      };
      tick();

      const recorder = new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        stopHardware();
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        if (blob.size < 400) return;
        setTranscribing(true);
        try {
          const res = await medicinesApi.transcribeAudio(blob, language);
          setTranscript(res.text);
        } catch (err) {
          setError(err instanceof Error ? err.message : "Voice transcription failed.");
        } finally {
          setTranscribing(false);
        }
      };

      recorder.start();
      setRecording(true);
    } catch {
      setError("Microphone access denied or unavailable in this browser.");
      stopHardware();
    }
  };

  const stopRecording = () => {
    setRecording(false);
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    } else {
      stopHardware();
    }
  };

  useEffect(() => {
    if (open) {
      startRecording();
    } else {
      stopRecording();
      setTranscript("");
      setError(null);
    }
    return () => stopHardware();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  return (
    <Dialog open={open} onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="sm:max-w-md sm:rounded-3xl p-5 sm:p-6" hideClose>
        <div className="flex items-start justify-between gap-2">
          <DialogHeader>
            <DialogTitle className="text-base">
              {recording
                ? "Listening..."
                : transcribing
                ? "Transcribing with Whisper..."
                : "Voice Input"}
            </DialogTitle>
            <DialogDescription>
              Supports Bangla (বাংলা), Banglish &amp; English
            </DialogDescription>
          </DialogHeader>
          <Badge variant="default" className="uppercase">
            {language === "auto" ? "BN / EN" : language}
          </Badge>
        </div>

        {/* Audio Visualizer */}
        <div className="my-7 flex items-center justify-center relative h-32">
          <div
            className="absolute h-28 w-28 rounded-full border-2 border-teal-500/35 transition-transform duration-75"
            style={{
              transform: `scale(${1 + volume * 0.45})`,
              opacity: recording ? 0.4 + volume * 0.5 : 0.15,
            }}
          />
          <div
            className="absolute h-20 w-20 rounded-full bg-teal-500/15 transition-transform duration-75"
            style={{ transform: `scale(${1 + volume * 0.25})` }}
          />
          <button
            type="button"
            onClick={recording ? stopRecording : startRecording}
            disabled={transcribing}
            className={`relative z-10 h-16 w-16 rounded-full flex items-center justify-center text-white shadow-lg transition-all cursor-pointer ${
              recording ? "bg-red-500 hover:bg-red-600" : "bg-teal-600 hover:bg-teal-700"
            }`}
            aria-label={recording ? "Stop and transcribe" : "Record again"}
          >
            {transcribing ? (
              <Loader2 className="h-6 w-6 animate-spin" />
            ) : recording ? (
              <Square className="h-5 w-5 fill-current" />
            ) : (
              <Mic className="h-6 w-6" />
            )}
          </button>
        </div>

        {error && (
          <p className="mb-3 rounded-xl bg-red-500/10 border border-red-500/30 px-3 py-2 text-xs text-red-500">
            {error}
          </p>
        )}

        <Textarea
          value={transcript}
          onChange={(e) => setTranscript(e.target.value)}
          placeholder={
            recording
              ? "Speak clearly, then tap the red stop button to transcribe..."
              : "Transcribed text will appear here (you can edit before sending)..."
          }
          rows={3}
        />

        <div className="mt-4 flex items-center justify-end gap-2">
          <Button variant="outline" onClick={onClose}>
            <X className="h-3.5 w-3.5" />
            Cancel
          </Button>
          <Button
            disabled={!transcript.trim() || transcribing}
            onClick={() => {
              onConfirm(transcript.trim());
              onClose();
            }}
          >
            <Check className="h-3.5 w-3.5" />
            Send Query
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
