"use client";

import React from "react";
import { Info, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface DisclaimerModalProps {
  open: boolean;
  onClose: () => void;
}

export function DisclaimerModal({ open, onClose }: DisclaimerModalProps) {
  return (
    <Dialog open={open} onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="sm:max-w-md space-y-4">
        <DialogHeader>
          <DialogTitle>Medical &amp; Platform Disclaimer</DialogTitle>
          <DialogDescription>
            Important safety and data-attribution information for MedRec users.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-3 text-xs leading-relaxed text-[var(--text-muted)]">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/60 p-3.5 space-y-1.5">
            <div className="flex items-center gap-2 font-semibold text-[var(--text)]">
              <ShieldAlert className="h-4 w-4 text-amber-500 shrink-0" />
              <span>Not Medical Advice</span>
            </div>
            <p>
              MedRec provides medicine information strictly for educational and informational
              reference. It does not diagnose medical conditions, prescribe medication, or replace
              professional clinical judgment. Always consult a registered doctor or licensed
              pharmacist before starting, changing, or stopping any medicine. In an emergency in
              Bangladesh, call <strong className="text-[var(--text)]">999</strong> or visit the
              nearest hospital immediately.
            </p>
          </div>

          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/60 p-3.5 space-y-1.5">
            <div className="flex items-center gap-2 font-semibold text-[var(--text)]">
              <Info className="h-4 w-4 text-[var(--accent-text)] shrink-0" />
              <span>Independent Platform (Not Affiliated with MedEx)</span>
            </div>
            <p>
              MedRec is an independent AI platform and is{" "}
              <strong className="text-[var(--text)]">
                not affiliated with, endorsed by, or officially connected to MedEx Bangladesh
              </strong>
              . Publicly available MedEx listings and monographs are referenced for user
              convenience. Medicine prices, pack sizes, and clinical details may change over time.
              Always verify with the physical medicine strip or a licensed pharmacist.
            </p>
          </div>
        </div>

        <div className="flex justify-end pt-1">
          <Button size="sm" onClick={onClose}>
            Understood
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
