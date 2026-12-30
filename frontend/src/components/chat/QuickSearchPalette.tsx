"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  BookOpen,
  Loader2,
  MessageSquare,
  Moon,
  Pill,
  Plus,
  Settings,
  Sun,
} from "lucide-react";
import { medicinesApi } from "@/lib/api";
import type { BrandCard, ChatSessionSummary } from "@/lib/types";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { Badge } from "@/components/ui/badge";

interface QuickSearchPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sessions: ChatSessionSummary[];
  theme: string;
  onSelectSession: (id: string) => void;
  onAskMedicine: (query: string) => void;
  onNewChat: () => void;
  onToggleTheme: () => void;
  onOpenSettings: () => void;
}

export function QuickSearchPalette({
  open,
  onOpenChange,
  sessions,
  theme,
  onSelectSession,
  onAskMedicine,
  onNewChat,
  onToggleTheme,
  onOpenSettings,
}: QuickSearchPaletteProps) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [medicines, setMedicines] = useState<BrandCard[]>([]);
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setMedicines([]);
      return;
    }
  }, [open]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!open || trimmed.length < 2) {
      setMedicines([]);
      setSearching(false);
      return;
    }

    let cancelled = false;
    setSearching(true);
    const timer = setTimeout(async () => {
      try {
        const res = await medicinesApi.search(trimmed, 6);
        if (!cancelled) setMedicines(res.items || []);
      } catch {
        if (!cancelled) setMedicines([]);
      } finally {
        if (!cancelled) setSearching(false);
      }
    }, 220);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query, open]);

  const filteredSessions = sessions
    .filter((s) =>
      !query.trim() ? true : s.title.toLowerCase().includes(query.trim().toLowerCase())
    )
    .slice(0, 5);

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange}>
      <CommandInput
        value={query}
        onValueChange={setQuery}
        placeholder="Search 25,481 MedEx medicines, chats, or actions..."
      />
      <CommandList>
        {searching && (
          <div className="flex items-center justify-center gap-2 py-4 text-xs text-[var(--text-muted)]">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-teal-500" />
            <span>Searching MedEx Bangladesh catalog...</span>
          </div>
        )}

        {!searching && medicines.length > 0 && (
          <CommandGroup heading="MedEx Bangladesh Medicines">
            {medicines.map((med) => (
              <CommandItem
                key={`med-${med.id}`}
                value={`med-${med.id}-${med.name}`}
                onSelect={() => {
                  onOpenChange(false);
                  onAskMedicine(
                    `Tell me the generic name, BDT price, dosage, and cheaper alternatives for ${med.name} ${med.strength} (${med.dosage_form}).`
                  );
                }}
              >
                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent-text)]">
                  <Pill className="h-3.5 w-3.5" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="font-semibold text-[var(--text)] truncate">{med.name}</span>
                    {med.strength && (
                      <Badge variant="default" className="px-1.5 py-0 text-[10px]">
                        {med.strength}
                      </Badge>
                    )}
                    {med.dosage_form && (
                      <span className="text-[10.5px] text-[var(--text-muted)]">
                        {med.dosage_form}
                      </span>
                    )}
                  </div>
                  <p className="truncate text-[11px] text-[var(--text-muted)]">
                    {med.generic_name} · {med.manufacturer_name}
                  </p>
                </div>
                {med.unit_price_raw && (
                  <span className="shrink-0 font-semibold tabular-nums text-[11px] text-[var(--text)]">
                    {med.unit_price_raw}
                  </span>
                )}
              </CommandItem>
            ))}
          </CommandGroup>
        )}

        {filteredSessions.length > 0 && (
          <CommandGroup heading="Recent Consultations">
            {filteredSessions.map((s) => (
              <CommandItem
                key={`sess-${s.id}`}
                value={`sess-${s.id}`}
                onSelect={() => {
                  onOpenChange(false);
                  onSelectSession(s.id);
                }}
              >
                <MessageSquare className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
                <span className="truncate text-[var(--text)]">{s.title}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}

        <CommandGroup heading="Quick Actions">
          <CommandItem
            value="action-new-chat"
            onSelect={() => {
              onOpenChange(false);
              onNewChat();
            }}
          >
            <Plus className="h-3.5 w-3.5 text-[var(--text-muted)]" />
            <span>New Consultation</span>
          </CommandItem>
          <CommandItem
            value="action-directory"
            onSelect={() => {
              onOpenChange(false);
              router.push("/medicines");
            }}
          >
            <BookOpen className="h-3.5 w-3.5 text-[var(--text-muted)]" />
            <span>Browse Medicine Directory &amp; Reviews</span>
          </CommandItem>
          <CommandItem
            value="action-toggle-theme"
            onSelect={() => {
              onOpenChange(false);
              onToggleTheme();
            }}
          >
            {theme === "dark" ? (
              <Sun className="h-3.5 w-3.5 text-amber-400" />
            ) : (
              <Moon className="h-3.5 w-3.5 text-slate-500" />
            )}
            <span>Switch to {theme === "dark" ? "Light" : "Dark"} Mode</span>
          </CommandItem>
          <CommandItem
            value="action-open-settings"
            onSelect={() => {
              onOpenChange(false);
              onOpenSettings();
            }}
          >
            <Settings className="h-3.5 w-3.5 text-[var(--text-muted)]" />
            <span>Open Settings</span>
          </CommandItem>
        </CommandGroup>

        {!searching && medicines.length === 0 && filteredSessions.length === 0 && query.trim().length >= 2 && (
          <CommandEmpty>No matching medicines or chats found.</CommandEmpty>
        )}
      </CommandList>
    </CommandDialog>
  );
}
