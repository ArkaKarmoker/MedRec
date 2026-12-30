"use client";

import React from "react";
import { AlertTriangle, ShieldAlert, ShieldCheck } from "lucide-react";
import type { InteractionReport } from "@/lib/types";

export function InteractionAlert({ report }: { report: InteractionReport }) {
  const hasFindings = report.findings && report.findings.length > 0;

  return (
    <div
      className={`rounded-2xl border p-4 shadow-sm ${
        hasFindings
          ? "border-amber-500/40 bg-amber-500/8"
          : "border-emerald-500/35 bg-emerald-500/8"
      }`}
    >
      <div className="flex items-center gap-2">
        {hasFindings ? (
          <ShieldAlert className="h-4 w-4 text-amber-500 shrink-0" />
        ) : (
          <ShieldCheck className="h-4 w-4 text-emerald-500 shrink-0" />
        )}
        <h4 className="text-xs font-semibold text-[var(--text)]">
          Drug Interaction Cross-Check (MedEx Monographs)
        </h4>
      </div>

      {report.resolved_medicines.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {report.resolved_medicines.map((m, i) => (
            <span
              key={i}
              className="rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 py-0.5 text-[11px] text-[var(--text)]"
            >
              {m.input} → <strong>{m.generic_name}</strong>
            </span>
          ))}
        </div>
      )}

      {hasFindings ? (
        <div className="mt-3 space-y-2">
          {report.findings.map((f, idx) => (
            <div
              key={idx}
              className={`rounded-xl border p-3 text-xs ${
                f.severity_hint === "high_caution"
                  ? "border-red-500/40 bg-red-500/10"
                  : "border-amber-500/35 bg-[var(--surface)]"
              }`}
            >
              <div className="flex items-center gap-1.5 font-semibold text-[var(--text)]">
                <AlertTriangle
                  className={`h-3.5 w-3.5 ${
                    f.severity_hint === "high_caution" ? "text-red-500" : "text-amber-500"
                  }`}
                />
                <span>
                  {f.generic_a} + {f.generic_b}
                </span>
                <span className="ml-auto rounded-full px-2 py-0.5 text-[10px] uppercase tracking-wider bg-[var(--surface-2)] text-[var(--text-muted)]">
                  {f.severity_hint.replace(/_/g, " ")}
                </span>
              </div>
              <p className="mt-1.5 text-[var(--text-muted)] leading-relaxed whitespace-pre-line">
                {f.interaction_notes}
              </p>
            </div>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-xs text-[var(--text-muted)]">
          No explicit cross-mention found in MedEx interaction texts for these generics. Always confirm
          combination therapy with a physician or pharmacist.
        </p>
      )}
    </div>
  );
}
