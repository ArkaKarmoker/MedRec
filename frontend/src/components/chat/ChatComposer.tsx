"use client";

import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowUp,
  Check,
  ChevronDown,
  ImagePlus,
  Loader2,
  Mic,
  Square,
  X,
} from "lucide-react";
import { medicinesApi } from "@/lib/api";
import { useToast } from "@/lib/toast-context";
import type { LanguagePref, ModelOption, VisionScanResult } from "@/lib/types";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { MedicineCard } from "./MedicineCard";
import { VoiceModal } from "./VoiceModal";
import { DisclaimerModal } from "../modals/DisclaimerModal";

interface ChatComposerProps {
  models: ModelOption[];
  selectedModel: string;
  onSelectModel: (id: string) => void;
  dualResponse: boolean;
  onToggleDual: (val: boolean) => void;
  language: LanguagePref;
  isStreaming: boolean;
  onSend: (query: string) => void;
  onStop?: () => void;
}

export function ChatComposer({
  models,
  selectedModel,
  onSelectModel,
  dualResponse,
  onToggleDual,
  language,
  isStreaming,
  onSend,
  onStop,
}: ChatComposerProps) {
  const [input, setInput] = useState("");
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [disclaimerOpen, setDisclaimerOpen] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [scanResult, setScanResult] = useState<VisionScanResult | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const { showToast } = useToast();

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [input]);

  const handleSubmit = () => {
    const trimmed = input.trim();
    if (!trimmed || isStreaming) return;
    setInput("");
    setScanResult(null);
    onSend(trimmed);
  };

  const handleImageSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;

    setScanning(true);
    try {
      const result = await medicinesApi.scanImage(file);
      setScanResult(result);
      if (result.suggested_question) {
        setInput(result.suggested_question);
      }
      showToast(
        result.matched_cards.length > 0
          ? `Detected ${result.matched_cards.length} verified medicine(s) from image!`
          : "Image analyzed. Review summary above.",
        "info"
      );
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to scan image", "error");
    } finally {
      setScanning(false);
    }
  };

  const currentModelLabel =
    models.find((m) => m.id === selectedModel)?.label || "Auto (Smart Fallback)";

  return (
    <div className="mx-auto w-full max-w-[840px] px-4 pb-3 pt-1 sm:px-6">
      {/* Animated Vision Scan Result Tray */}
      <AnimatePresence>
        {scanResult && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 6 }}
            transition={{ duration: 0.18 }}
            className="mb-3 rounded-2xl border border-[var(--border-strong)] bg-[var(--surface)] p-3.5 shadow-lg"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-[var(--text)]">
                  Prescription / Medicine Strip Scan Result
                </p>
                <p className="mt-0.5 text-xs text-[var(--text-muted)]">{scanResult.summary}</p>
              </div>
              <button
                type="button"
                onClick={() => setScanResult(null)}
                className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
                aria-label="Dismiss scan result"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {scanResult.matched_cards.length > 0 && (
              <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {scanResult.matched_cards.slice(0, 2).map((c) => (
                  <MedicineCard key={c.id} card={c} onAskAbout={(q) => onSend(q)} />
                ))}
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Floating ChatGPT / Perplexity Neutral Composer */}
      <div className="rounded-3xl border border-[var(--border)] bg-[var(--surface)] p-2.5 shadow-sm transition-colors focus-within:border-[var(--border-strong)]">
        <textarea
          ref={textareaRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSubmit();
            }
          }}
          rows={1}
          placeholder="Ask about any Bangladesh medicine, prices, interactions, or write in বাংলা..."
          className="w-full resize-none bg-transparent px-3 py-1.5 text-[15px] leading-relaxed text-[var(--text)] placeholder:text-[var(--text-muted)] focus:outline-none"
        />

        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 px-1.5 pt-1">
          {/* Left Controls: Dual View Pill + shadcn Dropdown Model Selector */}
          <div className="flex flex-wrap items-center gap-1.5">
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => onToggleDual(!dualResponse)}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer select-none",
                    dualResponse
                      ? "border-[var(--border-strong)] bg-[var(--surface-2)] text-[var(--text)]"
                      : "border-[var(--border)] bg-transparent text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)]"
                  )}
                >
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full transition-colors",
                      dualResponse ? "bg-[var(--accent)]" : "bg-[var(--text-muted)]/40"
                    )}
                  />
                  <span>Dual</span>
                </button>
              </TooltipTrigger>
              <TooltipContent>
                {dualResponse
                  ? "Dual Response ON: MedEx KB + General AI side-by-side"
                  : "Dual Response OFF: MedEx Verified KB only (faster)"}
              </TooltipContent>
            </Tooltip>

            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  type="button"
                  className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface-2)]/70 px-2.5 py-1 text-xs font-medium text-[var(--text)] hover:border-[var(--border-strong)] transition-colors cursor-pointer"
                >
                  <span className="max-w-[150px] truncate">{currentModelLabel}</span>
                  <ChevronDown className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" side="top" className="w-64 max-h-72 overflow-y-auto">
                {models.map((m) => (
                  <DropdownMenuItem
                    key={m.id}
                    onClick={() => onSelectModel(m.id)}
                    className={cn(
                      "flex-col items-start gap-0.5 py-2",
                      selectedModel === m.id && "bg-[var(--surface-2)] text-[var(--text)]"
                    )}
                  >
                    <div className="flex w-full items-center justify-between gap-2 text-xs font-semibold">
                      <span className="flex items-center gap-1.5">
                        {selectedModel === m.id && <Check className="h-3 w-3 text-[var(--accent-text)]" />}
                        {m.label}
                      </span>
                      <span className="text-[10px] font-normal text-[var(--text-muted)]">
                        {m.provider}
                      </span>
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)] leading-snug">
                      {m.description}
                    </p>
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          </div>

          {/* Right Controls: Image Scanner, Voice Input, Send / Stop */}
          <div className="flex items-center gap-1">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={handleImageSelected}
              className="hidden"
            />
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  disabled={scanning || isStreaming}
                  onClick={() => fileInputRef.current?.click()}
                  className="rounded-full p-2 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors disabled:opacity-45 cursor-pointer"
                  aria-label="Scan medicine strip or prescription photo"
                >
                  {scanning ? (
                    <Loader2 className="h-4 w-4 animate-spin text-[var(--text)]" />
                  ) : (
                    <ImagePlus className="h-4 w-4" />
                  )}
                </button>
              </TooltipTrigger>
              <TooltipContent>Scan strip / prescription photo</TooltipContent>
            </Tooltip>

            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  disabled={isStreaming}
                  onClick={() => setVoiceOpen(true)}
                  className="rounded-full p-2 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors disabled:opacity-45 cursor-pointer"
                  aria-label="Voice input"
                >
                  <Mic className="h-4 w-4" />
                </button>
              </TooltipTrigger>
              <TooltipContent>Voice input (বাংলা &amp; English)</TooltipContent>
            </Tooltip>

            {isStreaming ? (
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    onClick={onStop}
                    className="ml-1 flex h-8 w-8 items-center justify-center rounded-full bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)] hover:bg-[var(--btn-primary-hover)] transition-colors cursor-pointer"
                    aria-label="Stop generating"
                  >
                    <Square className="h-3 w-3 fill-current" />
                  </button>
                </TooltipTrigger>
                <TooltipContent>Stop generating</TooltipContent>
              </Tooltip>
            ) : (
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    disabled={!input.trim()}
                    onClick={handleSubmit}
                    className="ml-1 flex h-8 w-8 items-center justify-center rounded-full bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)] hover:bg-[var(--btn-primary-hover)] disabled:opacity-30 active:scale-95 transition-all cursor-pointer"
                    aria-label="Send message"
                  >
                    <ArrowUp className="h-4 w-4" />
                  </button>
                </TooltipTrigger>
                <TooltipContent>Send (Enter)</TooltipContent>
              </Tooltip>
            )}
          </div>
        </div>
      </div>

      <p className="mt-2 text-center text-[11px] leading-snug text-[var(--text-muted)]">
        <span className="hidden sm:inline">
          Independent AI (not affiliated with MedEx) · Consult a doctor before taking any medicine ·{" "}
        </span>
        <span className="sm:hidden">Consult a doctor before taking medicine · </span>
        <button
          type="button"
          onClick={() => setDisclaimerOpen(true)}
          className="underline underline-offset-2 hover:text-[var(--text)] transition-colors cursor-pointer"
        >
          Disclaimer
        </button>
      </p>

      <VoiceModal
        open={voiceOpen}
        language={language}
        onClose={() => setVoiceOpen(false)}
        onConfirm={(text) => {
          setInput(text);
          onSend(text);
        }}
      />

      <DisclaimerModal open={disclaimerOpen} onClose={() => setDisclaimerOpen(false)} />
    </div>
  );
}
