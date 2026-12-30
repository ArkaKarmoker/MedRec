"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "motion/react";
import {
  BookOpen,
  Building2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Loader2,
  Pill,
  Sparkles,
  Star,
  Tag,
} from "lucide-react";
import { medicinesApi } from "@/lib/api";
import type { AlternateBrandsData, BrandCard } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { AlternateBrandsTable } from "./AlternateBrandsTable";

interface MedicineCardProps {
  card: BrandCard;
  onAskAbout?: (query: string) => void;
}

export function MedicineCard({ card, onAskAbout }: MedicineCardProps) {
  const [imgError, setImgError] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [loadingAlt, setLoadingAlt] = useState(false);
  const [alternates, setAlternates] = useState<AlternateBrandsData | null>(null);

  const handleToggleAlternates = async () => {
    if (expanded) {
      setExpanded(false);
      return;
    }
    setExpanded(true);
    if (alternates) return;
    setLoadingAlt(true);
    try {
      const data = await medicinesApi.alternates(
        card.generic_name,
        card.dosage_form || undefined,
        card.strength || undefined
      );
      setAlternates(data);
    } catch {
      setAlternates({ generic_name: card.generic_name, total_found: 0, items: [] });
    } finally {
      setLoadingAlt(false);
    }
  };

  return (
    <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-3.5 transition-colors duration-150 hover:border-[var(--border-strong)]">
      <div className="flex gap-3">
        {/* Pack Thumbnail */}
        <div className="h-14 w-14 shrink-0 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--surface-2)] flex items-center justify-center">
          {card.pack_image_url && !imgError ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={card.pack_image_url}
              alt={card.name}
              className="h-full w-full object-cover"
              loading="lazy"
              referrerPolicy="no-referrer"
              onError={() => setImgError(true)}
            />
          ) : (
            <Pill className="h-5 w-5 text-[var(--text-muted)]/60" />
          )}
        </div>

        {/* Core Medicine Info */}
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5 min-w-0">
              <h4 className="font-semibold text-[var(--text)] text-sm truncate tracking-tight">
                {card.name}
              </h4>
              {card.strength && (
                <Badge variant="default" className="rounded-md px-1.5 py-0 text-[10.5px]">
                  {card.strength}
                </Badge>
              )}
              {card.dosage_form && (
                <Badge variant="secondary" className="rounded-md px-1.5 py-0 text-[10.5px] border-0">
                  {card.dosage_form}
                </Badge>
              )}
            </div>
            {card.medex_url && (
              <a
                href={card.medex_url}
                target="_blank"
                rel="noopener noreferrer"
                className="shrink-0 inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors"
                title="View on MedEx"
              >
                <span>MedEx</span>
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>

          <p className="mt-1 text-xs font-medium text-[var(--accent-text)] truncate">
            {card.generic_name}
          </p>

          <div className="mt-0.5 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px] text-[var(--text-muted)]">
            <span className="inline-flex items-center gap-1.5 min-w-0 truncate">
              <Building2 className="h-3 w-3 shrink-0 opacity-75" />
              <span className="truncate">{card.manufacturer_name}</span>
            </span>
            {card.review_count && card.review_count > 0 && card.average_rating != null ? (
              <Link
                href={`/medicines/${card.id}`}
                className="inline-flex items-center gap-1 font-medium text-[var(--text)] hover:text-[var(--accent-text)]"
              >
                <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                <span className="tabular-nums">{card.average_rating.toFixed(1)}</span>
                <span className="text-[var(--text-muted)]">({card.review_count})</span>
              </Link>
            ) : null}
          </div>
        </div>
      </div>

      {/* Pricing Row */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--surface-2)]/80 px-3 py-2 text-xs">
        <div className="flex items-center gap-3">
          <div>
            <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] block">
              Unit Price
            </span>
            <span className="font-semibold tabular-nums text-[var(--text)]">
              {card.unit_price_raw ||
                (card.unit_price_bdt != null ? `৳ ${card.unit_price_bdt.toFixed(2)}` : "N/A")}
            </span>
          </div>
          {(card.strip_price_raw || card.strip_price_bdt != null) && (
            <div className="border-l border-[var(--border)] pl-3">
              <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] block">
                Strip Price
              </span>
              <span className="font-semibold tabular-nums text-[var(--text)]">
                {card.strip_price_raw || `৳ ${card.strip_price_bdt?.toFixed(2)}`}
              </span>
            </div>
          )}
        </div>
        {card.pack_size_info && (
          <span className="text-[11px] text-[var(--text-muted)] truncate max-w-[145px]">
            {card.pack_size_info}
          </span>
        )}
      </div>

      {/* Actions (Clean monochrome row — zero neon button clutter) */}
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        {card.alternate_count > 0 && (
          <button
            type="button"
            onClick={handleToggleAlternates}
            className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-transparent px-2.5 py-1 text-[11px] font-medium text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
          >
            <Tag className="h-3 w-3 text-[var(--text-muted)]" />
            <span>Compare {card.alternate_count} alternates</span>
            {expanded ? <ChevronUp className="h-3 w-3 text-[var(--text-muted)]" /> : <ChevronDown className="h-3 w-3 text-[var(--text-muted)]" />}
          </button>
        )}
        {onAskAbout && (
          <button
            type="button"
            onClick={() =>
              onAskAbout(
                `Tell me the side effects, dosage, and precautions of ${card.name} ${card.strength} (${card.generic_name}).`
              )
            }
            className="inline-flex items-center gap-1 rounded-lg bg-[var(--surface-2)] px-2.5 py-1 text-[11px] font-medium text-[var(--text)] hover:bg-[var(--border)]/80 transition-colors cursor-pointer"
          >
            <Sparkles className="h-3 w-3 text-[var(--text-muted)]" />
            <span>Clinical details</span>
          </button>
        )}
        <Link
          href={`/medicines/${card.id}`}
          className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] transition-colors"
        >
          <BookOpen className="h-3 w-3" />
          <span>Reviews</span>
        </Link>
      </div>

      {/* Smooth Expandable Cheaper Alternatives Drawer */}
      <AnimatePresence initial={false}>
        {expanded && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.18 }}
            className="overflow-hidden"
          >
            <div className="mt-3 border-t border-[var(--border)] pt-3">
              {loadingAlt ? (
                <div className="flex items-center justify-center gap-2 py-4 text-xs text-[var(--text-muted)]">
                  <Loader2 className="h-4 w-4 animate-spin text-teal-500" />
                  <span>Comparing Bangladesh prices...</span>
                </div>
              ) : alternates ? (
                <AlternateBrandsTable data={alternates} highlightBrandId={card.id} compact />
              ) : null}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
