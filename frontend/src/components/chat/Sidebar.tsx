"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  BookOpen,
  Check,
  LogOut,
  MessageSquare,
  MoreHorizontal,
  Pencil,
  Pill,
  Pin,
  PinOff,
  Plus,
  Search,
  Settings,
  Share2,
  Trash2,
  X,
} from "lucide-react";
import type { ChatSessionSummary, User } from "@/lib/types";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

interface SidebarProps {
  open: boolean;
  onCloseMobile: () => void;
  sessions: ChatSessionSummary[];
  loadingSessions?: boolean;
  activeSessionId: string | null;
  user: User;
  onNewChat: () => void;
  onPrefetchSession?: (id: string) => void;
  onSelectSession: (id: string) => void;
  onRenameSession: (id: string, newTitle: string) => Promise<void>;
  onTogglePin: (id: string) => Promise<void>;
  onShareSession: (session: ChatSessionSummary) => void;
  onDeleteSession: (id: string) => void;
  onOpenSettings: () => void;
  onLogout: () => void;
}

export function Sidebar({
  open,
  onCloseMobile,
  sessions,
  loadingSessions = false,
  activeSessionId,
  user,
  onNewChat,
  onPrefetchSession,
  onSelectSession,
  onRenameSession,
  onTogglePin,
  onShareSession,
  onDeleteSession,
  onOpenSettings,
  onLogout,
}: SidebarProps) {
  const [search, setSearch] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");

  const filtered = sessions.filter((s) =>
    s.title.toLowerCase().includes(search.toLowerCase().trim())
  );
  const pinned = filtered.filter((s) => s.is_pinned);
  const recent = filtered.filter((s) => !s.is_pinned);

  const commitRename = async (id: string) => {
    const trimmed = editValue.trim();
    setEditingId(null);
    if (!trimmed) return;
    await onRenameSession(id, trimmed);
  };

  const renderItem = (s: ChatSessionSummary) => {
    const isActive = s.id === activeSessionId;
    const isEditing = editingId === s.id;

    return (
      <div
        key={s.id}
        className={cn(
          "group relative flex items-center justify-between rounded-xl px-2.5 py-2 text-xs transition-colors cursor-pointer",
          isActive
            ? "bg-[var(--surface-2)] text-[var(--text)] font-medium"
            : "text-[var(--text-muted)] hover:bg-[var(--surface-2)]/70 hover:text-[var(--text)]"
        )}
        onMouseEnter={() => onPrefetchSession?.(s.id)}
        onClick={() => {
          if (!isEditing) {
            onSelectSession(s.id);
            onCloseMobile();
          }
        }}
      >
        <div className="flex min-w-0 flex-1 items-center gap-2">
          {s.is_pinned ? (
            <Pin className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)]" />
          ) : (
            <MessageSquare className="h-3.5 w-3.5 shrink-0 opacity-60" />
          )}
          {isEditing ? (
            <div className="flex flex-1 items-center gap-1" onClick={(e) => e.stopPropagation()}>
              <input
                autoFocus
                value={editValue}
                onChange={(e) => setEditValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") commitRename(s.id);
                  if (e.key === "Escape") setEditingId(null);
                }}
                className="w-full rounded-md border border-[var(--border-strong)] bg-[var(--surface)] px-1.5 py-0.5 text-xs text-[var(--text)] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => commitRename(s.id)}
                className="text-[var(--text)] hover:opacity-80 cursor-pointer"
                aria-label="Save title"
              >
                <Check className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <span className="truncate">{s.title}</span>
          )}
        </div>

        {!isEditing && (
          <div onClick={(e) => e.stopPropagation()}>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  type="button"
                  className="rounded-md p-1 text-[var(--text-muted)] opacity-75 hover:bg-[var(--surface)] hover:text-[var(--text)] sm:opacity-0 sm:group-hover:opacity-100 data-[state=open]:opacity-100 cursor-pointer"
                  aria-label="Session options"
                >
                  <MoreHorizontal className="h-3.5 w-3.5" />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-36">
                <DropdownMenuItem
                  onClick={() => {
                    setEditingId(s.id);
                    setEditValue(s.title);
                  }}
                >
                  <Pencil className="h-3.5 w-3.5" />
                  <span>Rename</span>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => onTogglePin(s.id)}>
                  {s.is_pinned ? (
                    <>
                      <PinOff className="h-3.5 w-3.5" />
                      <span>Unpin</span>
                    </>
                  ) : (
                    <>
                      <Pin className="h-3.5 w-3.5" />
                      <span>Pin</span>
                    </>
                  )}
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => onShareSession(s)}>
                  <Share2 className="h-3.5 w-3.5" />
                  <span>Share</span>
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onClick={() => onDeleteSession(s.id)}
                  className="text-red-500 focus:bg-red-500/10 focus:text-red-500"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Delete</span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        )}
      </div>
    );
  };

  const displayName =
    [user.first_name, user.last_name].filter(Boolean).join(" ") || user.email.split("@")[0];
  const initial = (user.first_name || user.email || "U").charAt(0).toUpperCase();

  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-black/50 backdrop-blur-[2px] lg:hidden"
          onClick={onCloseMobile}
        />
      )}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-[272px] flex-col border-r border-[var(--border)] bg-[var(--sidebar-bg)] transition-transform duration-200 lg:static",
          open ? "translate-x-0" : "-translate-x-full lg:hidden"
        )}
      >
        {/* Brand Header */}
        <div className="flex h-13 items-center justify-between px-4 border-b border-[var(--border)]/70">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#0F766E] dark:bg-[#199E96] text-white">
              <Pill className="h-3.5 w-3.5" />
            </div>
            <div>
              <span className="block text-sm font-semibold tracking-tight text-[var(--text)] leading-tight">
                MedRec
              </span>
              <p className="text-[10px] text-[var(--text-muted)] leading-none mt-0.5">
                AI Medicine Assistant
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] lg:hidden cursor-pointer"
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* New Consultation + Filter / Quick Search */}
        <div className="p-3 space-y-2">
          <button
            type="button"
            onClick={() => {
              onNewChat();
              onCloseMobile();
            }}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 py-2 text-xs font-medium text-[var(--text)] hover:bg-[var(--surface-2)] hover:border-[var(--border-strong)] active:scale-[0.99] transition-all cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5 text-[var(--text-muted)]" />
            New Consultation
          </button>

          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter chats..."
              aria-label="Filter chats"
              className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] py-1.5 pl-8 pr-7 text-xs text-[var(--text)] placeholder:text-[var(--text-muted)] focus:border-[var(--border-strong)] focus:outline-none"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch("")}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer"
                aria-label="Clear chat filter"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Session List */}
        <div className="flex-1 overflow-y-auto px-2.5 pb-3 space-y-3">
          {loadingSessions && sessions.length === 0 ? (
            <div className="space-y-1.5 px-1 pt-1 animate-pulse">
              {[0, 1, 2, 3].map((k) => (
                <div key={k} className="h-8 rounded-xl bg-[var(--surface-2)]" />
              ))}
            </div>
          ) : (
            <>
              {pinned.length > 0 && (
                <div>
                  <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    Pinned
                  </p>
                  <div className="space-y-0.5">{pinned.map(renderItem)}</div>
                </div>
              )}

              {recent.length > 0 && (
                <div>
                  <p className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    Recent
                  </p>
                  <div className="space-y-0.5">{recent.map(renderItem)}</div>
                </div>
              )}

              {filtered.length === 0 && (
                <p className="px-3 py-6 text-center text-xs text-[var(--text-muted)]">
                  {search ? "No matching chats." : "No consultations yet."}
                </p>
              )}
            </>
          )}
        </div>

        {/* Pinned Directory Shortcut above User Profile */}
        <div className="border-t border-[var(--border)]/70 px-2.5 py-2">
          <Link
            href="/medicines"
            onClick={onCloseMobile}
            className="flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-xs font-medium text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors"
          >
            <span className="inline-flex items-center gap-2">
              <BookOpen className="h-3.5 w-3.5" />
              Medicine Directory &amp; Reviews
            </span>
            <span className="rounded border border-[var(--border)] bg-[var(--surface)] px-1.5 py-0.2 text-[10px] tabular-nums text-[var(--text-muted)]">
              25K
            </span>
          </Link>
        </div>

        {/* User Profile Footer */}
        <div className="border-t border-[var(--border)]/70 p-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--surface-2)] text-xs font-semibold text-[var(--text)]">
              {initial}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <p className="truncate text-xs font-semibold text-[var(--text)]">{displayName}</p>
                {user.email === "demo@medrecapp.com" && (
                  <span className="shrink-0 rounded border border-[var(--border)] bg-[var(--surface-2)] px-1 py-0.2 text-[9px] font-medium text-[var(--text-muted)]">
                    6h reset
                  </span>
                )}
              </div>
              <p className="truncate text-[10px] text-[var(--text-muted)]">{user.email}</p>
            </div>
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={onOpenSettings}
                  className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
                  aria-label="Settings"
                >
                  <Settings className="h-4 w-4" />
                </button>
              </TooltipTrigger>
              <TooltipContent>Settings</TooltipContent>
            </Tooltip>
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={onLogout}
                  className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-red-500/10 hover:text-red-500 cursor-pointer"
                  aria-label="Sign out"
                >
                  <LogOut className="h-4 w-4" />
                </button>
              </TooltipTrigger>
              <TooltipContent>Sign out</TooltipContent>
            </Tooltip>
          </div>
        </div>
      </aside>
    </>
  );
}
