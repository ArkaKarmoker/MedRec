"use client";

import React from "react";
import { ExternalLink, TrendingDown } from "lucide-react";
import type { AlternateBrandsData } from "@/lib/types";

interface AlternateBrandsTableProps {
  data: AlternateBrandsData;
  highlightBrandId?: number;
  compact?: boolean;
}

export function AlternateBrandsTable({
  data,
  highlightBrandId,
  compact = false,
}: AlternateBrandsTableProps) {
  if (!data.items || data.items.length === 0) {
    return (
      <p className="text-xs text-[var(--text-muted)] py-2">
        No alternative brands found for this exact filter.
      </p>
    );
  }

  const lowestPrice = data.items.reduce<number | null>((acc, item) => {
    if (item.unit_price_bdt == null) return acc;
    if (acc == null || item.unit_price_bdt < acc) return item.unit_price_bdt;
    return acc;
  }, null);

  return (
    <div
      className={
        compact
          ? ""
          : "rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 shadow-sm"
      }
    >
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <TrendingDown className="h-4 w-4 text-teal-500" />
          <h4 className="text-xs font-semibold text-[var(--text)]">
            Cheapest Bangladesh Alternatives: {data.generic_name}
          </h4>
        </div>
        <span className="rounded-full bg-[var(--surface-2)] px-2 py-0.5 text-[11px] text-[var(--text-muted)]">
          Showing {data.items.length} of {data.total_found}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-[var(--border)] text-[11px] text-[var(--text-muted)]">
              <th className="py-1.5 pr-3 font-medium">Brand</th>
              <th className="py-1.5 pr-3 font-medium">Manufacturer</th>
              <th className="py-1.5 pr-3 font-medium">Unit</th>
              <th className="py-1.5 pr-2 font-medium">Strip</th>
              <th className="py-1.5 text-right font-medium">Source</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]/60">
            {data.items.map((item) => {
              const isCheapest =
                lowestPrice != null &&
                item.unit_price_bdt != null &&
                item.unit_price_bdt <= lowestPrice;
              const isCurrent = highlightBrandId === item.id;
              return (
                <tr
                  key={item.id}
                  className={
                    isCurrent
                      ? "bg-teal-500/8"
                      : "hover:bg-[var(--surface-2)]/60 transition-colors"
                  }
                >
                  <td className="py-2 pr-3 font-medium text-[var(--text)] whitespace-nowrap">
                    {item.name}{" "}
                    <span className="text-[11px] font-normal text-[var(--text-muted)]">
                      {item.strength}
                    </span>
                    {isCheapest && (
                      <span className="ml-1.5 rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-600 dark:text-emerald-300">
                        Lowest
                      </span>
                    )}
                  </td>
                  <td className="py-2 pr-3 text-[var(--text-muted)] max-w-[160px] truncate">
                    {item.manufacturer_name}
                  </td>
                  <td className="py-2 pr-3 font-semibold text-[var(--text)] whitespace-nowrap">
                    {item.unit_price_raw || "—"}
                  </td>
                  <td className="py-2 pr-2 text-[var(--text-muted)] whitespace-nowrap">
                    {item.strip_price_raw || "—"}
                  </td>
                  <td className="py-2 text-right">
                    {item.medex_url && (
                      <a
                        href={item.medex_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center text-teal-600 dark:text-teal-400 hover:underline"
                        title="Open on MedEx"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
