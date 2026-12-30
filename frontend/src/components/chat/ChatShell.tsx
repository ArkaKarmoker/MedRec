"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useStickToBottom } from "use-stick-to-bottom";
import {
  ArrowDown,
  BookOpen,
  Loader2,
  Moon,
  PanelLeft,
  Pill,
  Search,
  Share2,
  SquarePen,
  Sun,
} from "lucide-react";
import { chatApi, consumeSseEndpoint, sessionsApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { resolveActiveBranch } from "@/lib/branch-tree";
import { useToast } from "@/lib/toast-context";
import type {
  AlternateBrandsData,
  BrandCard,
  ChatMessage,
  ChatSessionDetail,
  ChatSessionSummary,
  Citation,
  InteractionReport,
  ModelOption,
  ToolCallTrace,
} from "@/lib/types";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { ChatComposer } from "./ChatComposer";
import { EmptyWelcome } from "./EmptyWelcome";
import { MessageBubble } from "./MessageBubble";
import { QuickSearchPalette } from "./QuickSearchPalette";
import { Sidebar } from "./Sidebar";
import { SettingsModal } from "../modals/SettingsModal";
import { ShareModal } from "../modals/ShareModal";

interface ChatShellProps {
  initialSessionId?: string | null;
}

export function ChatShell({ initialSessionId = null }: ChatShellProps) {
  const router = useRouter();
  const params = useParams<{ sessionId?: string }>();
  const routeSessionId =
    typeof params?.sessionId === "string" ? params.sessionId : initialSessionId;
  const { user, loading: authLoading, theme, language, setTheme, logout } = useAuth();
  const { showToast } = useToast();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(routeSessionId);
  const [activeTitle, setActiveTitle] = useState("New Consultation");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingChat, setLoadingChat] = useState(false);

  const [models, setModels] = useState<ModelOption[]>([
    {
      id: "auto",
      label: "Auto (Smart Fallback)",
      provider: "Auto",
      description: "Automatic provider failover",
    },
  ]);
  const [selectedModel, setSelectedModel] = useState("auto");
  const [dualResponse, setDualResponse] = useState(true);
  const [isStreaming, setIsStreaming] = useState(false);

  const [activeBranchVersion, setActiveBranchVersion] = useState<Record<string, number>>({});
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [shortcutLabel, setShortcutLabel] = useState("Ctrl K");
  const [shareTarget, setShareTarget] = useState<ChatSessionSummary | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const sessionCacheRef = useRef<Map<string, ChatSessionDetail>>(new Map());
  const inflightPrefetchRef = useRef<Set<string>>(new Set());
  const loadSeqRef = useRef(0);
  const sessionsRef = useRef<ChatSessionSummary[]>([]);
  const activeSessionRef = useRef<string | null>(routeSessionId);
  const isStreamingRef = useRef(false);
  const initialQueryHandledRef = useRef(false);

  useEffect(() => {
    sessionsRef.current = sessions;
  }, [sessions]);
  useEffect(() => {
    activeSessionRef.current = activeSessionId;
  }, [activeSessionId]);
  useEffect(() => {
    isStreamingRef.current = isStreaming;
  }, [isStreaming]);
  const { scrollRef, contentRef, isAtBottom, scrollToBottom } = useStickToBottom({
    resize: "smooth",
    initial: "instant",
  });

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    const syncSidebar = () => setSidebarOpen(window.innerWidth >= 1024);
    syncSidebar();
    window.addEventListener("resize", syncSidebar);
    return () => window.removeEventListener("resize", syncSidebar);
  }, []);

  // Global Cmd/Ctrl + K quick search shortcut + OS-accurate shortcut badge
  useEffect(() => {
    if (
      typeof navigator !== "undefined" &&
      /Mac|iPhone|iPad|iPod/i.test(navigator.platform || navigator.userAgent)
    ) {
      setShortcutLabel("⌘K");
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const fetchSessions = useCallback(async () => {
    try {
      const list = await sessionsApi.list();
      setSessions(list);
    } catch {
      // handled silently
    } finally {
      setLoadingSessions(false);
    }
  }, []);

  useEffect(() => {
    if (!user) return;
    fetchSessions();
    chatApi
      .models()
      .then((res) => setModels(res.models))
      .catch(() => {});
  }, [user, fetchSessions]);

  const prefetchSession = useCallback((id: string) => {
    if (sessionCacheRef.current.has(id) || inflightPrefetchRef.current.has(id)) return;
    inflightPrefetchRef.current.add(id);
    sessionsApi
      .get(id)
      .then((detail) => {
        sessionCacheRef.current.set(id, detail);
      })
      .catch(() => {})
      .finally(() => {
        inflightPrefetchRef.current.delete(id);
      });
  }, []);

  const loadSession = useCallback(
    async (id: string) => {
      const seq = ++loadSeqRef.current;
      setActiveSessionId(id);

      // Immediately reflect known title from sidebar so header never flashes "New Consultation"
      const summary = sessionsRef.current.find((s) => s.id === id);
      if (summary) setActiveTitle(summary.title);

      // Instant 0ms render from in-memory cache (stale-while-revalidate in background)
      const cached = sessionCacheRef.current.get(id);
      if (cached) {
        setActiveTitle(cached.title);
        setMessages(cached.messages);
        setLoadingChat(false);
      } else {
        setLoadingChat(true);
      }

      try {
        const detail = await sessionsApi.get(id);
        sessionCacheRef.current.set(id, detail);
        if (loadSeqRef.current !== seq) return;
        setActiveTitle(detail.title);
        setMessages(detail.messages);
      } catch {
        if (loadSeqRef.current !== seq) return;
        if (!cached) {
          showToast("Could not load chat session.", "error");
          setActiveSessionId(null);
          setActiveTitle("New Consultation");
          setMessages([]);
        }
      } finally {
        if (loadSeqRef.current === seq) {
          setLoadingChat(false);
        }
      }
    },
    [showToast]
  );

  // Sync with Next.js URL (/chat vs /chat/[sessionId]) including browser Back/Forward
  useEffect(() => {
    if (!user) return;
    if (!routeSessionId) {
      if (activeSessionRef.current !== null && !isStreamingRef.current) {
        loadSeqRef.current += 1;
        setActiveSessionId(null);
        setActiveTitle("New Consultation");
        setMessages([]);
        setLoadingChat(false);
      }
      return;
    }
    if (isStreamingRef.current && activeSessionRef.current === routeSessionId) {
      return;
    }
    loadSession(routeSessionId);
  }, [user, routeSessionId, loadSession]);

  // Keep in-memory session cache fresh whenever settled messages change
  useEffect(() => {
    if (!activeSessionId || isStreaming || loadingChat) return;
    const summary = sessionsRef.current.find((s) => s.id === activeSessionId);
    const existing = sessionCacheRef.current.get(activeSessionId);
    if (existing || summary) {
      sessionCacheRef.current.set(activeSessionId, {
        ...(existing || summary!),
        title: activeTitle,
        messages,
      });
    }
  }, [activeSessionId, activeTitle, messages, isStreaming, loadingChat]);

  // Walk the true ChatGPT/Claude conversation tree (supporting both edited user turns & regenerated AI replies)
  const displayEntries = useMemo(
    () => resolveActiveBranch(messages, activeBranchVersion),
    [messages, activeBranchVersion]
  );

  /**
   * Creates a 60fps requestAnimationFrame token batcher so streaming deltas
   * update React state at most once per paint frame (ChatGPT/Claude zero-jank performance).
   */
  const createStreamBatcher = (targetMsgId: string) => {
    let pendingRag = "";
    let pendingGen = "";
    let rafId: number | null = null;

    const flush = () => {
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      if (!pendingRag && !pendingGen) return;
      const ragChunk = pendingRag;
      const genChunk = pendingGen;
      pendingRag = "";
      pendingGen = "";
      setMessages((prev) =>
        prev.map((m) =>
          m.id === targetMsgId
            ? {
                ...m,
                content: ragChunk ? m.content + ragChunk : m.content,
                dual_response: genChunk ? true : m.dual_response,
                general_content: genChunk ? (m.general_content || "") + genChunk : m.general_content,
              }
            : m
        )
      );
    };

    const schedule = () => {
      if (rafId === null) {
        rafId = requestAnimationFrame(flush);
      }
    };

    return {
      pushRag(delta: string) {
        pendingRag += delta;
        schedule();
      },
      pushGeneral(delta: string) {
        pendingGen += delta;
        schedule();
      },
      flush,
    };
  };

  const handleNewChat = useCallback(() => {
    abortRef.current?.abort();
    setActiveSessionId(null);
    setActiveTitle("New Consultation");
    setMessages([]);
    router.push("/chat");
  }, [router]);

  const handleSend = async (query: string) => {
    if (isStreaming) return;
    setIsStreaming(true);

    const leafParentId =
      displayEntries.length > 0 ? displayEntries[displayEntries.length - 1].message.id : null;
    const validLeafParent =
      leafParentId && !leafParentId.startsWith("temp-") ? leafParentId : null;
    const tempUserId = `temp-user-${Date.now()}`;
    const tempBotId = `temp-bot-${Date.now()}`;
    const nowIso = new Date().toISOString();

    const userMsg: ChatMessage = {
      id: tempUserId,
      session_id: activeSessionId || "",
      parent_id: validLeafParent,
      branch_group_id: null,
      version_index: 1,
      role: "user",
      content: query,
      general_content: null,
      dual_response: false,
      model_name: "",
      provider_name: "",
      tool_calls: [],
      medicine_cards: [],
      citations: [],
      safety_flags: [],
      latency_ms: null,
      user_feedback: null,
      created_at: nowIso,
    };

    const botPlaceholder: ChatMessage = {
      id: tempBotId,
      session_id: activeSessionId || "",
      parent_id: tempUserId,
      branch_group_id: null,
      version_index: 1,
      role: "assistant",
      content: "",
      general_content: null,
      dual_response: dualResponse,
      model_name: "",
      provider_name: "",
      tool_calls: [],
      medicine_cards: [],
      citations: [],
      safety_flags: [],
      followups: [],
      latency_ms: null,
      user_feedback: null,
      created_at: nowIso,
      isStreaming: true,
      statusMessage: "Searching 25,481 MedEx medicines...",
    };

    setMessages((prev) => [...prev, userMsg, botPlaceholder]);
    scrollToBottom();

    const controller = new AbortController();
    abortRef.current = controller;
    const batcher = createStreamBatcher(tempBotId);

    try {
      await consumeSseEndpoint(
        "/chat/stream",
        {
          query,
          session_id: activeSessionId,
          parent_id: validLeafParent,
          model: selectedModel,
          dual_response: dualResponse,
          language,
        },
        {
          onSession: (s) => {
            setActiveSessionId(s.session_id);
            setActiveTitle(s.title);
            if (!activeSessionId) {
              window.history.replaceState(null, "", `/chat/${s.session_id}`);
            }
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id === tempUserId) {
                  return {
                    ...m,
                    id: s.user_message_id,
                    session_id: s.session_id,
                    parent_id: s.user_parent_id ?? m.parent_id,
                    branch_group_id: s.user_branch_group_id ?? m.branch_group_id,
                    version_index: s.user_version_index ?? 1,
                  };
                }
                if (m.id === tempBotId) {
                  return { ...m, session_id: s.session_id, parent_id: s.user_message_id };
                }
                return m;
              })
            );
            fetchSessions();
          },
          onStatus: (st) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempBotId ? { ...m, statusMessage: st.message } : m))
            );
          },
          onRetrieval: (data) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempBotId
                  ? {
                      ...m,
                      tool_calls: (data.tool_calls as ToolCallTrace[]) || [],
                      medicine_cards: (data.medicine_cards as BrandCard[]) || [],
                      alternate_brands: (data.alternate_brands as AlternateBrandsData) || null,
                      interaction_report: (data.interaction_report as InteractionReport) || null,
                      citations: (data.citations as Citation[]) || [],
                      safety_flags: (data.safety_flags as string[]) || [],
                      followups: (data.followups as string[]) || [],
                    }
                  : m
              )
            );
          },
          onRagDelta: (delta) => batcher.pushRag(delta),
          onGeneralDelta: (delta) => batcher.pushGeneral(delta),
          onDone: (done) => {
            batcher.flush();
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempBotId
                  ? {
                      ...m,
                      id: done.message_id,
                      parent_id: done.parent_id,
                      branch_group_id: done.branch_group_id,
                      version_index: done.version_index,
                      model_name: done.model_name,
                      provider_name: done.provider_name,
                      latency_ms: done.latency_ms,
                      dual_response: done.dual_response,
                      isStreaming: false,
                      statusMessage: undefined,
                    }
                  : m
              )
            );
            fetchSessions();
          },
          onError: (msg) => {
            batcher.flush();
            showToast(msg, "error");
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempBotId
                  ? {
                      ...m,
                      content: m.content || `⚠️ ${msg}`,
                      isStreaming: false,
                      statusMessage: undefined,
                    }
                  : m
              )
            );
          },
        },
        controller.signal
      );
    } catch (err) {
      batcher.flush();
      if ((err as Error).name !== "AbortError") {
        showToast("Connection interrupted while streaming.", "error");
      }
      setMessages((prev) =>
        prev.map((m) =>
          m.id === tempBotId ? { ...m, isStreaming: false, statusMessage: undefined } : m
        )
      );
    } finally {
      batcher.flush();
      setIsStreaming(false);
      abortRef.current = null;
    }
  };

  const handleEditUserMessage = async (messageId: string, newContent: string) => {
    if (isStreaming) return;
    const targetEntry = displayEntries.find((e) => e.message.id === messageId);
    const orig = targetEntry?.message || messages.find((m) => m.id === messageId);
    if (!orig) return;

    const forkKey = targetEntry?.forkKey || orig.parent_id || "__root__";
    const userBranchGroup = orig.branch_group_id || orig.id;
    const nextUserVer =
      (targetEntry ? Math.max(...targetEntry.versions.map((v) => v.version_index || 1)) : orig.version_index) +
      1;
    const tempUserId = `temp-edit-user-${Date.now()}`;
    const tempBotId = `temp-edit-bot-${Date.now()}`;
    const nowIso = new Date().toISOString();

    const editedUserPlaceholder: ChatMessage = {
      id: tempUserId,
      session_id: orig.session_id,
      parent_id: orig.parent_id,
      branch_group_id: userBranchGroup,
      version_index: nextUserVer,
      role: "user",
      content: newContent,
      general_content: null,
      dual_response: false,
      model_name: "",
      provider_name: "",
      tool_calls: [],
      medicine_cards: [],
      citations: [],
      safety_flags: [],
      latency_ms: null,
      user_feedback: null,
      created_at: nowIso,
    };

    const botPlaceholder: ChatMessage = {
      id: tempBotId,
      session_id: orig.session_id,
      parent_id: tempUserId,
      branch_group_id: null,
      version_index: 1,
      role: "assistant",
      content: "",
      general_content: null,
      dual_response: dualResponse,
      model_name: "",
      provider_name: "",
      tool_calls: [],
      medicine_cards: [],
      citations: [],
      safety_flags: [],
      followups: [],
      latency_ms: null,
      user_feedback: null,
      created_at: new Date(Date.now() + 1).toISOString(),
      isStreaming: true,
      statusMessage: "Searching 25,481 MedEx medicines...",
    };

    setMessages((prev) => [
      ...prev.map((m) =>
        m.id === orig.id && !m.branch_group_id ? { ...m, branch_group_id: userBranchGroup } : m
      ),
      editedUserPlaceholder,
      botPlaceholder,
    ]);
    // Switch this fork immediately to the new edited branch
    const nextSiblingIdx = targetEntry ? targetEntry.versions.length : 1;
    setActiveBranchVersion((prev) => ({ ...prev, [forkKey]: nextSiblingIdx }));
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;
    const batcher = createStreamBatcher(tempBotId);

    try {
      await consumeSseEndpoint(
        "/chat/edit",
        {
          message_id: messageId,
          content: newContent,
          model: selectedModel,
          dual_response: dualResponse,
          language,
        },
        {
          onSession: (s) => {
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id === tempUserId) {
                  return {
                    ...m,
                    id: s.user_message_id,
                    parent_id: s.user_parent_id ?? m.parent_id,
                    branch_group_id: s.user_branch_group_id ?? m.branch_group_id,
                    version_index: s.user_version_index ?? nextUserVer,
                  };
                }
                if (m.id === tempBotId) {
                  return { ...m, parent_id: s.user_message_id };
                }
                return m;
              })
            );
          },
          onStatus: (st) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempBotId ? { ...m, statusMessage: st.message } : m))
            );
          },
          onRetrieval: (data) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempBotId
                  ? {
                      ...m,
                      tool_calls: (data.tool_calls as ToolCallTrace[]) || [],
                      medicine_cards: (data.medicine_cards as BrandCard[]) || [],
                      alternate_brands: (data.alternate_brands as AlternateBrandsData) || null,
                      interaction_report: (data.interaction_report as InteractionReport) || null,
                      citations: (data.citations as Citation[]) || [],
                      safety_flags: (data.safety_flags as string[]) || [],
                      followups: (data.followups as string[]) || [],
                    }
                  : m
              )
            );
          },
          onRagDelta: (delta) => batcher.pushRag(delta),
          onGeneralDelta: (delta) => batcher.pushGeneral(delta),
          onDone: (done) => {
            batcher.flush();
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempBotId
                  ? {
                      ...m,
                      id: done.message_id,
                      parent_id: done.parent_id,
                      branch_group_id: done.branch_group_id,
                      version_index: done.version_index,
                      model_name: done.model_name,
                      provider_name: done.provider_name,
                      latency_ms: done.latency_ms,
                      dual_response: done.dual_response,
                      isStreaming: false,
                      statusMessage: undefined,
                    }
                  : m
              )
            );
            fetchSessions();
          },
          onError: (errMsg) => {
            batcher.flush();
            showToast(errMsg, "error");
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempBotId
                  ? { ...m, content: m.content || `⚠️ ${errMsg}`, isStreaming: false, statusMessage: undefined }
                  : m
              )
            );
          },
        },
        controller.signal
      );
    } catch (err) {
      batcher.flush();
      if ((err as Error).name !== "AbortError") {
        showToast("Connection interrupted while streaming edited prompt.", "error");
      }
      setMessages((prev) =>
        prev.map((m) => (m.id === tempBotId ? { ...m, isStreaming: false, statusMessage: undefined } : m))
      );
    } finally {
      batcher.flush();
      setIsStreaming(false);
      abortRef.current = null;
    }
  };

  const handleRegenerate = async (messageId: string, modelOverride?: string) => {
    if (isStreaming) return;
    const targetEntry = displayEntries.find((e) => e.message.id === messageId);
    const orig = targetEntry?.message || messages.find((m) => m.id === messageId);
    if (!orig) return;

    const forkKey = targetEntry?.forkKey || orig.parent_id || orig.id;
    const branchKey = orig.branch_group_id || orig.id;
    const nextVer =
      (targetEntry ? Math.max(...targetEntry.versions.map((v) => v.version_index || 1)) : orig.version_index) +
      1;
    const tempRegenId = `temp-regen-${Date.now()}`;
    const placeholder: ChatMessage = {
      ...orig,
      id: tempRegenId,
      branch_group_id: branchKey,
      version_index: nextVer,
      content: "",
      general_content: null,
      medicine_cards: [],
      tool_calls: [],
      citations: [],
      followups: [],
      user_feedback: null,
      created_at: new Date().toISOString(),
      isStreaming: true,
      statusMessage: modelOverride
        ? `Regenerating with ${models.find((m) => m.id === modelOverride)?.label || modelOverride}...`
        : "Regenerating verified clinical answer...",
    };

    setMessages((prev) => [
      ...prev.map((m) =>
        m.id === orig.id && !m.branch_group_id ? { ...m, branch_group_id: branchKey } : m
      ),
      placeholder,
    ]);

    const nextSiblingIdx = targetEntry ? targetEntry.versions.length : 1;
    setActiveBranchVersion((prev) => ({ ...prev, [forkKey]: nextSiblingIdx }));
    setIsStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;
    const batcher = createStreamBatcher(tempRegenId);

    try {
      await consumeSseEndpoint(
        "/chat/regenerate",
        {
          message_id: messageId,
          model: modelOverride || selectedModel,
          dual_response: dualResponse,
          language,
        },
        {
          onStatus: (st) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempRegenId ? { ...m, statusMessage: st.message } : m))
            );
          },
          onRetrieval: (data) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempRegenId
                  ? {
                      ...m,
                      tool_calls: (data.tool_calls as ToolCallTrace[]) || [],
                      medicine_cards: (data.medicine_cards as BrandCard[]) || [],
                      alternate_brands: (data.alternate_brands as AlternateBrandsData) || null,
                      interaction_report: (data.interaction_report as InteractionReport) || null,
                      citations: (data.citations as Citation[]) || [],
                      safety_flags: (data.safety_flags as string[]) || [],
                      followups: (data.followups as string[]) || [],
                    }
                  : m
              )
            );
          },
          onRagDelta: (delta) => batcher.pushRag(delta),
          onGeneralDelta: (delta) => batcher.pushGeneral(delta),
          onDone: (done) => {
            batcher.flush();
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempRegenId
                  ? {
                      ...m,
                      id: done.message_id,
                      branch_group_id: done.branch_group_id,
                      version_index: done.version_index,
                      model_name: done.model_name,
                      provider_name: done.provider_name,
                      latency_ms: done.latency_ms,
                      dual_response: done.dual_response,
                      isStreaming: false,
                      statusMessage: undefined,
                    }
                  : m
              )
            );
          },
          onError: (errMsg) => {
            batcher.flush();
            showToast(errMsg, "error");
            setMessages((prev) => prev.filter((m) => m.id !== tempRegenId));
          },
        },
        controller.signal
      );
    } finally {
      batcher.flush();
      setIsStreaming(false);
      abortRef.current = null;
    }
  };

  const handleSendRef = useRef<((q: string) => void) | null>(null);
  handleSendRef.current = handleSend;

  // Support deep-link handoff from Medicine Directory ("Ask MedRec AI" -> /chat?q=...)
  useEffect(() => {
    if (!user || initialQueryHandledRef.current || typeof window === "undefined") return;
    const sp = new URLSearchParams(window.location.search);
    const q = sp.get("q")?.trim();
    if (q) {
      initialQueryHandledRef.current = true;
      window.history.replaceState(null, "", "/chat");
      handleSendRef.current?.(q);
    }
  }, [user]);

  const handleFeedback = async (messageId: string, rating: "up" | "down") => {
    try {
      await chatApi.feedback(messageId, rating);
      setMessages((prev) =>
        prev.map((m) => (m.id === messageId ? { ...m, user_feedback: rating } : m))
      );
      showToast(
        rating === "up"
          ? "Thanks for the positive feedback!"
          : "Feedback recorded. Thanks for helping us improve."
      );
    } catch {
      showToast("Failed to save feedback.", "error");
    }
  };

  if (authLoading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--bg)]">
        <Loader2 className="h-7 w-7 animate-spin text-teal-500" />
      </div>
    );
  }

  const userInitial = (user.first_name || user.email || "U").charAt(0).toUpperCase();
  const activeSessionObj = sessions.find((s) => s.id === activeSessionId) || null;

  return (
    <div className="flex h-screen overflow-hidden bg-[var(--bg)]">
      <Sidebar
        open={sidebarOpen}
        onCloseMobile={() => {
          if (typeof window !== "undefined" && window.innerWidth < 1024) {
            setSidebarOpen(false);
          }
        }}
        sessions={sessions}
        loadingSessions={loadingSessions}
        activeSessionId={activeSessionId}
        user={user}
        onNewChat={handleNewChat}
        onPrefetchSession={prefetchSession}
        onSelectSession={(id) => {
          if (id === activeSessionId) return;
          router.push(`/chat/${id}`);
        }}
        onRenameSession={async (id, newTitle) => {
          const updated = await sessionsApi.rename(id, newTitle);
          setSessions((prev) => prev.map((s) => (s.id === id ? updated : s)));
          const cached = sessionCacheRef.current.get(id);
          if (cached) sessionCacheRef.current.set(id, { ...cached, title: updated.title });
          if (id === activeSessionId) setActiveTitle(updated.title);
          showToast("Chat renamed.");
        }}
        onTogglePin={async (id) => {
          await sessionsApi.togglePin(id);
          await fetchSessions();
          showToast("Pin status updated.");
        }}
        onShareSession={(s) => setShareTarget(s)}
        onDeleteSession={async (id) => {
          await sessionsApi.remove(id);
          sessionCacheRef.current.delete(id);
          setSessions((prev) => prev.filter((s) => s.id !== id));
          if (id === activeSessionId) {
            handleNewChat();
          }
          showToast("Chat deleted.");
        }}
        onOpenSettings={() => setSettingsOpen(true)}
        onLogout={async () => {
          sessionCacheRef.current.clear();
          await logout();
          router.replace("/login");
        }}
      />

      {/* Main Chat Canvas */}
      <main className="relative flex min-w-0 flex-1 flex-col bg-[var(--bg)]">
        {/* Slim Glassmorphic ChatGPT/Perplexity Header */}
        <header className="flex h-13 shrink-0 items-center justify-between border-b border-[var(--border)]/70 bg-[var(--bg)]/85 px-3 sm:px-4 backdrop-blur-md">
          <div className="flex items-center gap-2 min-w-0">
            {!sidebarOpen && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    onClick={handleNewChat}
                    className="flex items-center gap-2 rounded-xl pr-1.5 py-0.5 hover:opacity-90 transition-opacity cursor-pointer"
                    aria-label="MedRec Home"
                  >
                    <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#0F766E] dark:bg-[#199E96] text-white">
                      <Pill className="h-3.5 w-3.5" />
                    </div>
                    <span className="hidden sm:inline text-sm font-semibold tracking-tight text-[var(--text)]">
                      MedRec
                    </span>
                  </button>
                </TooltipTrigger>
                <TooltipContent>New consultation</TooltipContent>
              </Tooltip>
            )}

            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => setSidebarOpen((v) => !v)}
                  className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                  aria-label="Toggle sidebar"
                >
                  <PanelLeft className="h-4.5 w-4.5" />
                </button>
              </TooltipTrigger>
              <TooltipContent>{sidebarOpen ? "Close sidebar" : "Open sidebar"}</TooltipContent>
            </Tooltip>

            {!sidebarOpen && (
              <>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <button
                      type="button"
                      onClick={handleNewChat}
                      className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                      aria-label="New consultation"
                    >
                      <SquarePen className="h-4 w-4" />
                    </button>
                  </TooltipTrigger>
                  <TooltipContent>New consultation</TooltipContent>
                </Tooltip>
                <span className="h-4 w-px bg-[var(--border)] mx-0.5 shrink-0" />
              </>
            )}

            <h2 className="truncate text-sm font-semibold tracking-tight text-[var(--text)]">
              {activeTitle}
            </h2>
          </div>

          <div className="flex items-center gap-1.5">
            <Link
              href="/medicines"
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-3 py-1 text-xs font-medium text-[var(--text-muted)] hover:border-[var(--border-strong)] hover:text-[var(--text)] transition-colors"
            >
              <BookOpen className="h-3.5 w-3.5" />
              <span className="hidden md:inline">Directory</span>
            </Link>

            {/* Single Global Quick Search Trigger (responsive mobile icon + OS-aware shortcut) */}
            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              aria-label={`Quick search (${shortcutLabel})`}
              className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--surface-2)]/70 p-1.5 sm:px-3 sm:py-1 text-xs text-[var(--text-muted)] hover:border-[var(--border-strong)] hover:text-[var(--text)] transition-colors cursor-pointer"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Quick search</span>
              <kbd className="hidden sm:inline rounded bg-[var(--surface)] px-1.5 py-0.2 text-[10px] font-medium border border-[var(--border)]">
                {shortcutLabel}
              </kbd>
            </button>

            {activeSessionObj && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    onClick={() => setShareTarget(activeSessionObj)}
                    className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-3 py-1 text-xs font-medium text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
                  >
                    <Share2 className="h-3.5 w-3.5" />
                    <span className="hidden sm:inline">Share</span>
                  </button>
                </TooltipTrigger>
                <TooltipContent>Share public link</TooltipContent>
              </Tooltip>
            )}

            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => setTheme(theme === "dark" ? "light" : "dark", true)}
                  className="rounded-full p-2 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                  aria-label="Toggle theme"
                >
                  {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
                </button>
              </TooltipTrigger>
              <TooltipContent>Switch theme</TooltipContent>
            </Tooltip>
          </div>
        </header>

        {/* Scrollable Message Stream with use-stick-to-bottom */}
        <div className="relative flex-1 overflow-hidden">
          <div ref={scrollRef} className="h-full overflow-y-auto">
            <div
              ref={contentRef}
              className="mx-auto w-full max-w-[840px] px-4 py-6 sm:px-6 space-y-7 pb-14"
            >
              {loadingChat ? (
                <div className="space-y-6 pt-4 animate-pulse">
                  <div className="flex justify-end">
                    <div className="h-10 w-56 rounded-3xl bg-[var(--surface-2)]" />
                  </div>
                  <div className="flex items-start gap-3.5">
                    <div className="h-8 w-8 shrink-0 rounded-xl bg-[var(--surface-2)]" />
                    <div className="flex-1 space-y-2.5 pt-1">
                      <div className="h-3.5 w-3/4 rounded-lg bg-[var(--surface-2)]" />
                      <div className="h-3.5 w-full rounded-lg bg-[var(--surface-2)]" />
                      <div className="h-3.5 w-2/3 rounded-lg bg-[var(--surface-2)]" />
                    </div>
                  </div>
                </div>
              ) : displayEntries.length === 0 ? (
                <EmptyWelcome onSelect={handleSend} />
              ) : (
                displayEntries.map((entry, entryIdx) => {
                  const visibleMsg = entry.message;
                  const isLatestAssistant =
                    entryIdx === displayEntries.length - 1 && visibleMsg.role === "assistant";
                  return (
                    <MessageBubble
                      key={`${entry.forkKey}-${visibleMsg.role}`}
                      message={visibleMsg}
                      isLatest={isLatestAssistant}
                      versions={entry.versions}
                      activeVersionIdx={entry.activeIdx}
                      models={models}
                      isStreamingAny={isStreaming}
                      onSelectVersion={(newIdx) =>
                        setActiveBranchVersion((prev) => ({ ...prev, [entry.forkKey]: newIdx }))
                      }
                      onFeedback={handleFeedback}
                      onRegenerate={handleRegenerate}
                      onEditUserMessage={handleEditUserMessage}
                      onAskAbout={handleSend}
                      userInitial={userInitial}
                    />
                  );
                })
              )}
            </div>
          </div>

          {/* Floating ChatGPT-Style Scroll-to-Bottom Button */}
          <AnimatePresence>
            {!isAtBottom && displayEntries.length > 0 && (
              <motion.button
                type="button"
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 8 }}
                transition={{ duration: 0.15 }}
                onClick={() => scrollToBottom()}
                className="absolute bottom-4 left-1/2 -translate-x-1/2 z-10 inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--surface)]/95 px-3 py-1.5 text-xs font-medium text-[var(--text)] shadow-lg backdrop-blur-md hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
              >
                <ArrowDown className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                <span>Jump to latest</span>
              </motion.button>
            )}
          </AnimatePresence>
        </div>

        {/* Floating Pill Composer */}
        <ChatComposer
          models={models}
          selectedModel={selectedModel}
          onSelectModel={setSelectedModel}
          dualResponse={dualResponse}
          onToggleDual={setDualResponse}
          language={language}
          isStreaming={isStreaming}
          onSend={handleSend}
          onStop={() => abortRef.current?.abort()}
        />
      </main>

      <QuickSearchPalette
        open={commandOpen}
        onOpenChange={setCommandOpen}
        sessions={sessions}
        theme={theme}
        onSelectSession={(id) => {
          if (id === activeSessionId) return;
          router.push(`/chat/${id}`);
        }}
        onAskMedicine={handleSend}
        onNewChat={handleNewChat}
        onToggleTheme={() => setTheme(theme === "dark" ? "light" : "dark", true)}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onAllSessionsDeleted={() => {
          sessionCacheRef.current.clear();
          setSessions([]);
          handleNewChat();
        }}
      />

      <ShareModal session={shareTarget} onClose={() => setShareTarget(null)} />
    </div>
  );
}
