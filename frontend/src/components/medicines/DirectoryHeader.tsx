"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BookOpen, MessageSquare, Moon, Pill, Settings, Sun } from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { SettingsModal } from "@/components/modals/SettingsModal";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

export function DirectoryHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, theme, setTheme } = useAuth();
  const [settingsOpen, setSettingsOpen] = useState(false);

  const isDirectory = pathname.startsWith("/medicines");
  const initial = (user?.first_name || user?.email || "U").charAt(0).toUpperCase();

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-[var(--border)]/80 bg-[var(--bg)]/90 backdrop-blur-md">
        <div className="mx-auto flex h-13 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex items-center gap-4">
            <Link href="/chat" className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#0F766E] dark:bg-[#199E96] text-white">
                <Pill className="h-3.5 w-3.5" />
              </div>
              <span className="text-sm font-semibold tracking-tight text-[var(--text)]">MedRec</span>
            </Link>

            <nav className="flex items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-0.5 text-xs">
              <Link
                href="/chat"
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 font-medium transition-colors",
                  !isDirectory
                    ? "bg-[var(--surface)] text-[var(--text)] shadow-2xs"
                    : "text-[var(--text-muted)] hover:text-[var(--text)]"
                )}
              >
                <MessageSquare className="h-3.5 w-3.5" />
                <span>AI Chat</span>
              </Link>
              <Link
                href="/medicines"
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 font-medium transition-colors",
                  isDirectory
                    ? "bg-[var(--surface)] text-[var(--text)] shadow-2xs"
                    : "text-[var(--text-muted)] hover:text-[var(--text)]"
                )}
              >
                <BookOpen className="h-3.5 w-3.5" />
                <span>Directory</span>
              </Link>
            </nav>
          </div>

          <div className="flex items-center gap-1.5">
            <Tooltip>
              <TooltipTrigger asChild>
                <button
                  type="button"
                  onClick={() => setTheme(theme === "dark" ? "light" : "dark", Boolean(user))}
                  className="rounded-full p-2 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                  aria-label="Toggle theme"
                >
                  {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
                </button>
              </TooltipTrigger>
              <TooltipContent>Switch theme</TooltipContent>
            </Tooltip>

            {user ? (
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    onClick={() => setSettingsOpen(true)}
                    className="inline-flex items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--surface)] py-1 pl-1.5 pr-2.5 text-xs font-medium text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
                  >
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[var(--surface-2)] text-[11px] font-semibold">
                      {initial}
                    </span>
                    <Settings className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                  </button>
                </TooltipTrigger>
                <TooltipContent>Profile, Settings &amp; My Reviews</TooltipContent>
              </Tooltip>
            ) : (
              <Link
                href="/login"
                className="rounded-xl bg-[var(--btn-primary-bg)] px-3.5 py-1.5 text-xs font-semibold text-[var(--btn-primary-fg)] hover:bg-[var(--btn-primary-hover)] transition-colors"
              >
                Sign In
              </Link>
            )}
          </div>
        </div>
      </header>

      {user && (
        <SettingsModal
          open={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          onAllSessionsDeleted={() => router.push("/chat")}
        />
      )}
    </>
  );
}
