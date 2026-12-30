"use client";

import React, { useState } from "react";
import { DisclaimerModal } from "@/components/modals/DisclaimerModal";

export function SiteFooter() {
  const [disclaimerOpen, setDisclaimerOpen] = useState(false);

  return (
    <>
      <footer className="mt-8 border-t border-[var(--border)]/70 py-4 px-4 text-center text-[11px] leading-relaxed text-[var(--text-muted)]">
        <div className="mx-auto max-w-6xl">
          <span>
            MedRec is an independent platform (not affiliated with MedEx Bangladesh). For
            reference only. Always consult a registered doctor or pharmacist.{" "}
          </span>
          <button
            type="button"
            onClick={() => setDisclaimerOpen(true)}
            className="underline underline-offset-2 text-[var(--text-muted)] hover:text-[var(--text)] transition-colors cursor-pointer"
          >
            Disclaimer
          </button>
        </div>
      </footer>

      <DisclaimerModal open={disclaimerOpen} onClose={() => setDisclaimerOpen(false)} />
    </>
  );
}
