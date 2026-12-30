import React from "react";
import Link from "next/link";
import { ArrowRight, Pill, Share2 } from "lucide-react";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { SiteFooter } from "@/components/layout/SiteFooter";
import { resolveActiveBranch } from "@/lib/branch-tree";
import type { ChatSessionDetail } from "@/lib/types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8001";

async function fetchSharedSession(shareId: string): Promise<ChatSessionDetail | null> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/sessions/public/${shareId}`, {
      cache: "no-store",
    });
    if (!res.ok) return null;
    return (await res.json()) as ChatSessionDetail;
  } catch {
    return null;
  }
}

export default async function SharedChatPage({
  params,
}: {
  params: Promise<{ shareId: string }>;
}) {
  const { shareId } = await params;
  const session = await fetchSharedSession(shareId);

  return (
    <div className="min-h-screen bg-[var(--bg)] flex flex-col">
      <header className="sticky top-0 z-20 border-b border-[var(--border)] bg-[var(--surface)]/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-4xl items-center justify-between px-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#0F766E] dark:bg-[#199E96] text-white">
              <Pill className="h-3.5 w-3.5" />
            </div>
            <span className="text-sm font-semibold text-[var(--text)]">MedRec</span>
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--text-muted)]">
              <Share2 className="h-3 w-3" /> Shared Chat
            </span>
          </div>
          <Link
            href="/chat"
            className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--btn-primary-bg)] px-3.5 py-1.5 text-xs font-semibold text-[var(--btn-primary-fg)] hover:bg-[var(--btn-primary-hover)] transition-colors"
          >
            Try MedRec
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </header>

      <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-8">
        {!session ? (
          <div className="rounded-3xl border border-[var(--border)] bg-[var(--surface)] p-10 text-center">
            <h1 className="text-lg font-semibold text-[var(--text)]">Shared conversation not found</h1>
            <p className="mt-2 text-xs text-[var(--text-muted)]">
              This share link may have been revoked or never existed.
            </p>
            <Link
              href="/chat"
              className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700"
            >
              Open MedRec
            </Link>
          </div>
        ) : (
          <>
            <div className="mb-8 text-center">
              <h1 className="text-xl font-bold text-[var(--text)]">{session.title}</h1>
              <p className="mt-1 text-xs text-[var(--text-muted)]">
                Read-only shared consultation from MedRec
              </p>
            </div>
            <div className="space-y-6">
              {resolveActiveBranch(session.messages, {}).map((entry) => (
                <MessageBubble key={entry.message.id} message={entry.message} readOnly />
              ))}
            </div>
          </>
        )}
      </main>

      <SiteFooter />
    </div>
  );
}
