"use client";

import React from "react";
import { motion } from "motion/react";
import { ArrowUpRight, Pill, ShieldCheck, Sparkles, TrendingDown } from "lucide-react";

const EXAMPLES = [
  {
    icon: Pill,
    title: "Brand & Generic Lookup",
    subtitle: "Indications, dosage & verified BDT price",
    query: "What is the generic name, BDT price, and dosage of Napa Extra?",
  },
  {
    icon: TrendingDown,
    title: "Cheaper Bangladesh Alternatives",
    subtitle: "Compare lowest unit & strip prices",
    query: "Find cheaper Bangladesh alternatives for Sergel 20 mg Capsule.",
  },
  {
    icon: ShieldCheck,
    title: "Drug Interaction Check",
    subtitle: "Cross-check MedEx clinical monographs",
    query: "Can I take Aspirin and Clopidogrel together? Check drug interactions.",
  },
  {
    icon: Sparkles,
    title: "বাংলা / Banglish Query",
    subtitle: "Ask naturally in বাংলা or Banglish",
    query: "এলার্জির জন্য সাধারণ ওষুধ ও কম দামের ব্র্যান্ড কী কী?",
  },
];

interface EmptyWelcomeProps {
  onSelect: (query: string) => void;
}

export function EmptyWelcome({ onSelect }: EmptyWelcomeProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22, ease: "easeOut" }}
      className="mx-auto flex max-w-2xl flex-col items-center justify-center pt-10 pb-6 text-center"
    >
      <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#0F766E] dark:bg-[#199E96] text-white">
        <Pill className="h-5 w-5" />
      </div>

      <h1 className="text-2xl font-semibold tracking-tight text-[var(--text)] sm:text-3xl">
        What medicine can I help you check?
      </h1>
      <p className="mt-2 max-w-lg text-sm leading-relaxed text-[var(--text-muted)]">
        Grounded in <strong className="font-medium text-[var(--text)]">25,481 verified MedEx Bangladesh medicines</strong>{" "}
        across <strong className="font-medium text-[var(--text)]">1,950 generics</strong>. Ask in English, বাংলা,
        voice, or scan a prescription strip.
      </p>

      <div className="mt-7 grid w-full grid-cols-1 gap-2.5 sm:grid-cols-2">
        {EXAMPLES.map((ex, i) => {
          const Icon = ex.icon;
          return (
            <button
              key={i}
              type="button"
              onClick={() => onSelect(ex.query)}
              className="group flex flex-col text-left rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 transition-colors duration-150 hover:border-[var(--border-strong)] hover:bg-[var(--surface-2)]/60 cursor-pointer"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <div className="rounded-lg bg-[var(--surface-2)] p-1.5 text-[var(--text-muted)] group-hover:text-[var(--text)] transition-colors">
                    <Icon className="h-3.5 w-3.5" />
                  </div>
                  <span className="text-xs font-semibold text-[var(--text)]">{ex.title}</span>
                </div>
                <ArrowUpRight className="h-3.5 w-3.5 text-[var(--text-muted)] transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[var(--text)]" />
              </div>
              <p className="mt-2 text-xs leading-relaxed text-[var(--text-muted)] line-clamp-2">
                {ex.query}
              </p>
            </button>
          );
        })}
      </div>
    </motion.div>
  );
}
