"use client";

import React, { memo, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import {
  AlertOctagon,
  ArrowRight,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  Database,
  ExternalLink,
  Pencil,
  Pill,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import type { ChatMessage, ModelOption } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { StreamingMarkdown } from "./StreamingMarkdown";
import { MedicineCard } from "./MedicineCard";
import { AlternateBrandsTable } from "./AlternateBrandsTable";
import { InteractionAlert } from "./InteractionAlert";

interface MessageBubbleProps {
  message: ChatMessage;
  isLatest?: boolean;
  versions?: ChatMessage[];
  activeVersionIdx?: number;
  models?: ModelOption[];
  isStreamingAny?: boolean;
  onSelectVersion?: (idx: number) => void;
  onFeedback?: (messageId: string, rating: "up" | "down") => void;
  onRegenerate?: (messageId: string, modelOverride?: string) => void;
  onEditUserMessage?: (messageId: string, newContent: string) => void;
  onAskAbout?: (query: string) => void;
  readOnly?: boolean;
  userInitial?: string;
}

export const MessageBubble = memo(function MessageBubble({
  message,
  isLatest = false,
  versions,
  activeVersionIdx = 0,
  models = [],
  isStreamingAny = false,
  onSelectVersion,
  onFeedback,
  onRegenerate,
  onEditUserMessage,
  onAskAbout,
  readOnly = false,
}: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);
  const [showTools, setShowTools] = useState(false);
  const [activeTab, setActiveTab] = useState<"kb" | "general" | "split">("split");
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState(message.content);
  const editTextareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    setDraft(message.content);
  }, [message.content, message.id]);

  useEffect(() => {
    if (isEditing && editTextareaRef.current) {
      const el = editTextareaRef.current;
      el.focus();
      el.setSelectionRange(el.value.length, el.value.length);
      el.style.height = "auto";
      el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
    }
  }, [isEditing]);

  const handleCopy = async () => {
    const combined =
      message.dual_response && message.general_content
        ? `${message.content}\n\n---\n\nGeneral AI Insight:\n${message.general_content}`
        : message.content;
    await navigator.clipboard.writeText(combined);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const totalVersions = versions && versions.length > 1 ? versions.length : 1;
  const canEdit =
    !readOnly &&
    !isStreamingAny &&
    Boolean(onEditUserMessage) &&
    !message.id.startsWith("temp-");

  const handleCommitEdit = () => {
    const trimmed = draft.trim();
    if (!trimmed || !onEditUserMessage) return;
    if (trimmed === message.content.trim()) {
      setIsEditing(false);
      return;
    }
    setIsEditing(false);
    onEditUserMessage(message.id, trimmed);
  };

  if (message.role === "user") {
    return (
      <motion.div
        initial={{ opacity: 0, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.16, ease: "easeOut" }}
        className="flex justify-end"
      >
        {isEditing ? (
          <div className="w-full rounded-2xl border border-[var(--border-strong)] bg-[var(--surface)] p-3 shadow-md">
            <textarea
              ref={editTextareaRef}
              value={draft}
              onChange={(e) => {
                setDraft(e.target.value);
                e.target.style.height = "auto";
                e.target.style.height = `${Math.min(e.target.scrollHeight, 220)}px`;
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  setDraft(message.content);
                  setIsEditing(false);
                } else if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleCommitEdit();
                }
              }}
              rows={2}
              className="w-full resize-none bg-transparent text-[15px] leading-relaxed text-[var(--text)] focus:outline-none"
              placeholder="Edit your question..."
            />
            <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-[var(--border)]/70 pt-2.5">
              <span className="text-[11px] text-[var(--text-muted)]">
                Editing creates a new branch · previous answers stay accessible
              </span>
              <div className="flex items-center gap-1.5">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setDraft(message.content);
                    setIsEditing(false);
                  }}
                >
                  Cancel
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={!draft.trim()}
                  onClick={handleCommitEdit}
                >
                  Save &amp; Submit
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <div className="group max-w-[85%] sm:max-w-[75%]">
            <div className="rounded-3xl rounded-br-lg bg-[var(--surface-2)] border border-[var(--border)]/80 px-4 py-2.5 text-[15px] leading-relaxed text-[var(--text)] whitespace-pre-wrap break-words shadow-2xs">
              {message.content}
            </div>
            <div
              className={cn(
                "mt-1.5 flex items-center justify-end gap-1 transition-opacity",
                totalVersions > 1 ? "opacity-100" : "opacity-0 group-hover:opacity-100 focus-within:opacity-100"
              )}
            >
              {/* User Turn Branch Switcher (< 1 / 2 >) */}
              {totalVersions > 1 && onSelectVersion && (
                <div className="mr-1 inline-flex items-center gap-0.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-1 py-0.5 text-[11px] text-[var(--text-muted)]">
                  <button
                    type="button"
                    disabled={activeVersionIdx <= 0}
                    onClick={() => onSelectVersion(activeVersionIdx - 1)}
                    className="rounded p-0.5 disabled:opacity-35 hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
                    aria-label="Previous prompt version"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                  </button>
                  <span className="px-1 font-medium tabular-nums text-[var(--text)]">
                    {activeVersionIdx + 1}/{totalVersions}
                  </span>
                  <button
                    type="button"
                    disabled={activeVersionIdx >= totalVersions - 1}
                    onClick={() => onSelectVersion(activeVersionIdx + 1)}
                    className="rounded p-0.5 disabled:opacity-35 hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
                    aria-label="Next prompt version"
                  >
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              {canEdit && (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <button
                      type="button"
                      onClick={() => {
                        setDraft(message.content);
                        setIsEditing(true);
                      }}
                      className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                      aria-label="Edit message"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                  </TooltipTrigger>
                  <TooltipContent>Edit message</TooltipContent>
                </Tooltip>
              )}

              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    onClick={handleCopy}
                    className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                    aria-label="Copy prompt"
                  >
                    {copied ? (
                      <Check className="h-3.5 w-3.5 text-teal-500" />
                    ) : (
                      <Copy className="h-3.5 w-3.5" />
                    )}
                  </button>
                </TooltipTrigger>
                <TooltipContent>{copied ? "Copied!" : "Copy prompt"}</TooltipContent>
              </Tooltip>
            </div>
          </div>
        )}
      </motion.div>
    );
  }

  const hasSafety = message.safety_flags && message.safety_flags.length > 0;
  const hasTools = message.tool_calls && message.tool_calls.length > 0;
  const hasCards = message.medicine_cards && message.medicine_cards.length > 0;
  const hasDual = Boolean(message.dual_response && message.general_content);
  const totalToolMs = (message.tool_calls || []).reduce((acc, tc) => acc + (tc.duration_ms || 0), 0);
  const showFollowups =
    !readOnly &&
    isLatest &&
    !message.isStreaming &&
    onAskAbout &&
    message.followups &&
    message.followups.length > 0;

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
      className="w-full space-y-3"
    >
      {/* Perplexity / Claude Style Flush Header Row (Avatar + Brand + Verification Trace on ONE clean rail) */}
      <div className="flex flex-wrap items-center gap-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-[#0F766E] dark:bg-[#199E96] text-white">
            <Pill className="h-3.5 w-3.5" />
          </div>
          <span className="text-xs font-semibold tracking-tight text-[var(--text)]">MedRec</span>
        </div>

        {/* Live Streaming Status Indicator */}
        {message.isStreaming && message.statusMessage && !message.content && (
          <div className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--surface-2)]/80 px-3 py-0.5 text-[11px] text-[var(--text-muted)]">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[var(--accent)] opacity-70" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-[var(--accent)]" />
            </span>
            <span className="font-medium text-[var(--text)]">{message.statusMessage}</span>
          </div>
        )}

        {hasTools && (
          <button
            type="button"
            onClick={() => setShowTools((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface-2)]/70 px-2.5 py-0.5 text-[11px] font-medium text-[var(--text-muted)] hover:border-[var(--border-strong)] hover:text-[var(--text)] transition-colors cursor-pointer"
          >
            <ShieldCheck className="h-3 w-3 text-[var(--accent-text)]" />
            <span>
              Verified across {message.tool_calls.length} MedEx{" "}
              {message.tool_calls.length === 1 ? "query" : "queries"}
              {totalToolMs > 0 ? ` · ${(totalToolMs / 1000).toFixed(2)}s` : ""}
            </span>
            {showTools ? (
              <ChevronUp className="h-3 w-3 opacity-70" />
            ) : (
              <ChevronDown className="h-3 w-3 opacity-70" />
            )}
          </button>
        )}
      </div>

      <div className="min-w-0 space-y-3.5">
        {/* Expandable Tool Execution Details */}
        {hasTools && (
          <AnimatePresence initial={false}>
            {showTools && (
              <motion.div
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
                transition={{ duration: 0.16 }}
                className="overflow-hidden"
              >
                <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/60 p-2.5 text-[11px] space-y-1.5">
                  {message.tool_calls.map((tc, i) => (
                    <div
                      key={i}
                      className="flex items-center justify-between gap-2 text-[var(--text-muted)]"
                    >
                      <span className="font-mono text-[var(--text)]">{tc.tool}</span>
                      <span className="tabular-nums">
                        {tc.result_count} hits · {tc.duration_ms}ms
                      </span>
                    </div>
                  ))}
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        )}

        {/* Emergency Clinical Safety Alert Banner */}
        {hasSafety && (
          <div className="rounded-2xl border border-red-500/45 bg-red-500/10 p-3.5 flex items-start gap-3 shadow-xs">
            <AlertOctagon className="h-5 w-5 text-red-500 shrink-0 mt-0.5" />
            <div className="text-xs leading-relaxed">
              <p className="font-semibold text-red-600 dark:text-red-400">
                Urgent Medical Safety Notice
              </p>
              <p className="mt-0.5 text-[var(--text)]">
                Your message mentions potential emergency symptoms or overdose risk. Please seek
                immediate emergency medical care or call <strong>999</strong> (Bangladesh National
                Emergency Service) right away. Do not rely on an AI chatbot for emergencies.
              </p>
            </div>
          </div>
        )}

        {/* Generative UI: Perplexity-Style Verified Medicine Cards */}
        {hasCards && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {message.medicine_cards.slice(0, 4).map((card) => (
              <MedicineCard
                key={card.id}
                card={card}
                onAskAbout={readOnly ? undefined : onAskAbout}
              />
            ))}
          </div>
        )}

        {/* Generative UI: Cheapest Bangladesh Alternatives Comparison Table */}
        {message.alternate_brands && message.alternate_brands.items.length > 0 && (
          <AlternateBrandsTable data={message.alternate_brands} />
        )}

        {/* Generative UI: Drug Interaction Cross-Check Alert */}
        {message.interaction_report && <InteractionAlert report={message.interaction_report} />}

        {/* Main Clinical Answer (Clean Editorial Canvas or Dual-Response Tabs) */}
        {(message.content || message.general_content) && (
          <div
            className={cn(
              hasDual
                ? "rounded-2xl border border-[var(--border)] bg-[var(--surface)] overflow-hidden shadow-xs"
                : "space-y-3"
            )}
          >
            {/* shadcn Tabs bar when Dual Response is active */}
            {hasDual && (
              <div className="flex items-center justify-between border-b border-[var(--border)] bg-[var(--surface-2)]/50 px-3.5 py-2">
                <Tabs
                  value={activeTab}
                  onValueChange={(v) => setActiveTab(v as "kb" | "general" | "split")}
                >
                  <TabsList className="h-8">
                    <TabsTrigger value="split" className="text-[11px] px-2.5">
                      Dual View
                    </TabsTrigger>
                    <TabsTrigger value="kb" className="text-[11px] px-2.5">
                      <Database className="h-3 w-3 text-[var(--accent-text)]" />
                      MedEx Verified
                    </TabsTrigger>
                    <TabsTrigger value="general" className="text-[11px] px-2.5">
                      <Sparkles className="h-3 w-3 text-[var(--text-muted)]" />
                      General AI
                    </TabsTrigger>
                  </TabsList>
                </Tabs>
              </div>
            )}

            <div className={cn(hasDual ? "p-4 sm:p-5 space-y-5" : "pt-0.5 space-y-3")}>
              {/* MedEx Grounded Clinical Answer */}
              {(!hasDual || activeTab === "split" || activeTab === "kb") && (
                <div>
                  {hasDual && (
                    <div className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold text-[var(--accent-text)]">
                      <Database className="h-3.5 w-3.5" />
                      <span>MedRec Verified Knowledge Base</span>
                    </div>
                  )}
                  <StreamingMarkdown
                    content={message.content || ""}
                    isStreaming={Boolean(message.isStreaming)}
                  />
                </div>
              )}

              {/* General AI Supplementary Perspective */}
              {hasDual && (activeTab === "split" || activeTab === "general") && (
                <div
                  className={
                    activeTab === "split" ? "border-t border-[var(--border)] pt-4" : ""
                  }
                >
                  <div className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold text-[var(--text-muted)]">
                    <Sparkles className="h-3.5 w-3.5" />
                    <span>General AI Perspective ({message.model_name || "AI"})</span>
                  </div>
                  <StreamingMarkdown
                    content={message.general_content || ""}
                    isStreaming={Boolean(message.isStreaming)}
                  />
                </div>
              )}
            </div>

            {/* Verified Perplexity-Style Source Pills */}
            {message.citations && message.citations.length > 0 && (
              <div
                className={cn(
                  "flex flex-wrap items-center gap-1.5",
                  hasDual
                    ? "border-t border-[var(--border)] bg-[var(--surface-2)]/40 px-4 py-2.5"
                    : "pt-2"
                )}
              >
                <span className="text-[11px] font-medium text-[var(--text-muted)] mr-1">
                  Sources:
                </span>
                {message.citations.slice(0, 5).map((cit, i) => (
                  <a
                    key={i}
                    href={cit.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--text)] hover:border-[var(--border-strong)] hover:text-[var(--accent-text)] transition-colors"
                  >
                    <span className="flex h-3.5 w-3.5 items-center justify-center rounded-full bg-[var(--surface-2)] text-[9px] font-semibold text-[var(--text-muted)]">
                      {i + 1}
                    </span>
                    <span className="max-w-[170px] truncate">{cit.title}</span>
                    <ExternalLink className="h-2.5 w-2.5 shrink-0 opacity-60" />
                  </a>
                ))}
              </div>
            )}
          </div>
        )}

        {/* ChatGPT / Claude Style Action Toolbar & Metadata */}
        {!message.isStreaming && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5 text-xs text-[var(--text-muted)]">
            <div className="flex items-center gap-0.5">
              {/* Assistant Branch Version Switcher */}
              {totalVersions > 1 && onSelectVersion && (
                <div className="mr-1.5 inline-flex items-center gap-0.5 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-1 py-0.5 text-[11px]">
                  <button
                    type="button"
                    disabled={activeVersionIdx <= 0}
                    onClick={() => onSelectVersion(activeVersionIdx - 1)}
                    className="rounded p-0.5 disabled:opacity-35 hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
                    aria-label="Previous version"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                  </button>
                  <span className="px-1 font-medium tabular-nums text-[var(--text)]">
                    {activeVersionIdx + 1}/{totalVersions}
                  </span>
                  <button
                    type="button"
                    disabled={activeVersionIdx >= totalVersions - 1}
                    onClick={() => onSelectVersion(activeVersionIdx + 1)}
                    className="rounded p-0.5 disabled:opacity-35 hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
                    aria-label="Next version"
                  >
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    onClick={handleCopy}
                    className="rounded-lg p-1.5 hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                    aria-label="Copy response"
                  >
                    {copied ? (
                      <Check className="h-3.5 w-3.5 text-teal-500" />
                    ) : (
                      <Copy className="h-3.5 w-3.5" />
                    )}
                  </button>
                </TooltipTrigger>
                <TooltipContent>{copied ? "Copied!" : "Copy answer"}</TooltipContent>
              </Tooltip>

              {!readOnly && onFeedback && (
                <>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        onClick={() => onFeedback(message.id, "up")}
                        className={cn(
                          "rounded-lg p-1.5 hover:bg-[var(--surface-2)] transition-colors cursor-pointer",
                          message.user_feedback === "up"
                            ? "text-teal-500 bg-teal-500/10"
                            : "hover:text-[var(--text)]"
                        )}
                        aria-label="Helpful response"
                      >
                        <ThumbsUp className="h-3.5 w-3.5" />
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>Good response</TooltipContent>
                  </Tooltip>

                  <Tooltip>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        onClick={() => onFeedback(message.id, "down")}
                        className={cn(
                          "rounded-lg p-1.5 hover:bg-[var(--surface-2)] transition-colors cursor-pointer",
                          message.user_feedback === "down"
                            ? "text-red-500 bg-red-500/10"
                            : "hover:text-[var(--text)]"
                        )}
                        aria-label="Needs improvement"
                      >
                        <ThumbsDown className="h-3.5 w-3.5" />
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>Needs improvement</TooltipContent>
                  </Tooltip>
                </>
              )}

              {/* ChatGPT / Claude Style Regenerate + Model Switch Menu */}
              {!readOnly && onRegenerate && message.provider_name !== "System" && (
                models.length > 1 ? (
                  <DropdownMenu>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <DropdownMenuTrigger asChild>
                          <button
                            type="button"
                            disabled={isStreamingAny}
                            className="inline-flex items-center gap-0.5 rounded-lg px-1.5 py-1.5 hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors disabled:opacity-40 cursor-pointer"
                            aria-label="Regenerate or switch model"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                            <ChevronDown className="h-2.5 w-2.5 opacity-70" />
                          </button>
                        </DropdownMenuTrigger>
                      </TooltipTrigger>
                      <TooltipContent>Regenerate or switch model</TooltipContent>
                    </Tooltip>
                    <DropdownMenuContent align="start" className="w-56">
                      <DropdownMenuItem onClick={() => onRegenerate(message.id)}>
                        <RefreshCw className="h-3.5 w-3.5 text-teal-500" />
                        <span className="font-medium">Try again</span>
                      </DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <div className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                        Switch model
                      </div>
                      {models.map((m) => (
                        <DropdownMenuItem
                          key={m.id}
                          onClick={() => onRegenerate(message.id, m.id)}
                          className="justify-between"
                        >
                          <span className="truncate">{m.label}</span>
                          <span className="text-[10px] text-[var(--text-muted)]">{m.provider}</span>
                        </DropdownMenuItem>
                      ))}
                    </DropdownMenuContent>
                  </DropdownMenu>
                ) : (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <button
                        type="button"
                        disabled={isStreamingAny}
                        onClick={() => onRegenerate(message.id)}
                        className="rounded-lg p-1.5 hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors disabled:opacity-40 cursor-pointer"
                        aria-label="Regenerate response"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                      </button>
                    </TooltipTrigger>
                    <TooltipContent>Regenerate</TooltipContent>
                  </Tooltip>
                )
              )}
            </div>

            <div className="flex items-center gap-2 text-[11px]">
              {message.model_name && (
                <Badge variant="secondary" className="font-normal">
                  {message.provider_name ? `${message.provider_name} · ` : ""}
                  {message.model_name}
                </Badge>
              )}
              {message.latency_ms != null && (
                <span className="tabular-nums opacity-75">
                  {(message.latency_ms / 1000).toFixed(1)}s
                </span>
              )}
            </div>
          </div>
        )}

        {/* Perplexity-Style One-Click Follow-Up Suggestions */}
        {showFollowups && (
          <motion.div
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2, delay: 0.05 }}
            className="pt-2 space-y-1.5"
          >
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              Related follow-ups
            </p>
            <div className="flex flex-col gap-1.5">
              {message.followups!.map((suggestion, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => onAskAbout(suggestion)}
                  className="group flex items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3.5 py-2 text-left text-xs font-medium text-[var(--text)] transition-colors hover:border-[var(--border-strong)] hover:bg-[var(--surface-2)] cursor-pointer"
                >
                  <span className="leading-snug">{suggestion}</span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--text)]" />
                </button>
              ))}
            </div>
          </motion.div>
        )}
      </div>
    </motion.div>
  );
});
