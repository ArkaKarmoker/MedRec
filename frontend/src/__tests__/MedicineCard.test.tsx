import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TooltipProvider } from "@/components/ui/tooltip";
import { MedicineCard } from "@/components/chat/MedicineCard";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { resolveActiveBranch } from "@/lib/branch-tree";
import type { BrandCard, ChatMessage } from "@/lib/types";

const sampleCard: BrandCard = {
  id: 101,
  name: "Sergel",
  strength: "20 mg",
  dosage_form: "Capsule",
  medicine_type: "Allopathic",
  generic_id: 5,
  generic_name: "Esomeprazole",
  therapeutic_class: "Proton Pump Inhibitor",
  manufacturer_name: "Healthcare Pharmaceuticals Ltd.",
  unit_price_bdt: 7.0,
  unit_price_raw: "৳ 7.00",
  strip_price_bdt: 70.0,
  strip_price_raw: "৳ 70.00",
  pack_size_info: "(10 x 10: ৳ 700.00)",
  pack_image_url: "",
  medex_url: "https://medex.com.bd/brands/sergel-20-mg",
  alternate_count: 289,
};

function makeMsg(overrides: Partial<ChatMessage>): ChatMessage {
  return {
    id: "m",
    session_id: "s1",
    parent_id: null,
    branch_group_id: null,
    version_index: 1,
    role: "user",
    content: "hello",
    general_content: null,
    dual_response: false,
    model_name: "",
    provider_name: "",
    tool_calls: [],
    medicine_cards: [],
    citations: [],
    safety_flags: [],
    latency_ms: null,
    user_feedback: null,
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

describe("MedicineCard Generative UI", () => {
  it("renders brand name, generic, BDT prices, and alternate count", () => {
    render(<MedicineCard card={sampleCard} onAskAbout={vi.fn()} />);
    expect(screen.getByText("Sergel")).toBeTruthy();
    expect(screen.getByText("20 mg")).toBeTruthy();
    expect(screen.getByText("Esomeprazole")).toBeTruthy();
    expect(screen.getByText("৳ 7.00")).toBeTruthy();
    expect(screen.getByText("৳ 70.00")).toBeTruthy();
    expect(screen.getByText(/Compare 289 alternates/i)).toBeTruthy();
  });
});

describe("MessageBubble Streamdown, Safety, Edit & Follow-ups", () => {
  it("renders emergency warning banner, sanitizes XSS, and triggers clickable follow-ups", () => {
    const onAskAbout = vi.fn();
    const msg = makeMsg({
      id: "m1",
      branch_group_id: "b1",
      role: "assistant",
      content: "Safe info <script>window.__xss=true</script> **Esomeprazole**",
      model_name: "gemini-2.5-flash",
      provider_name: "Gemini",
      tool_calls: [{ tool: "search_medicine", args: {}, result_count: 3, duration_ms: 120 }],
      medicine_cards: [sampleCard],
      citations: [
        { title: "Sergel 20 mg", generic_name: "Esomeprazole", url: "https://medex.com.bd" },
      ],
      safety_flags: ["EMERGENCY_CARDIAC_RESPIRATORY"],
      followups: ["Compare cheaper Bangladesh alternatives for Sergel 20 mg (Esomeprazole)"],
      latency_ms: 1200,
      user_feedback: "up",
    });

    const { container } = render(
      <TooltipProvider>
        <MessageBubble message={msg} isLatest onAskAbout={onAskAbout} />
      </TooltipProvider>
    );
    expect(screen.getByText(/Urgent Medical Safety Notice/i)).toBeTruthy();
    expect(screen.getByText(/999/)).toBeTruthy();
    expect(container.querySelector("script")).toBeNull();

    const chip = screen.getByText(/Compare cheaper Bangladesh alternatives for Sergel/i);
    fireEvent.click(chip);
    expect(onAskAbout).toHaveBeenCalledTimes(1);
  });

  it("supports inline user message editing with Save & Submit", () => {
    const onEdit = vi.fn();
    const userMsg = makeMsg({
      id: "u1",
      role: "user",
      content: "Price of Sergel 20 mg?",
    });

    render(
      <TooltipProvider>
        <MessageBubble message={userMsg} onEditUserMessage={onEdit} />
      </TooltipProvider>
    );

    fireEvent.click(screen.getByLabelText("Edit message"));
    const box = screen.getByPlaceholderText("Edit your question...");
    fireEvent.change(box, { target: { value: "Price of Napa Extra?" } });
    fireEvent.click(screen.getByText("Save & Submit"));

    expect(onEdit).toHaveBeenCalledWith("u1", "Price of Napa Extra?");
  });
});

describe("Conversation Tree Branching (resolveActiveBranch)", () => {
  it("switches entire downstream thread cleanly when toggling edited user branches", () => {
    const msgs: ChatMessage[] = [
      makeMsg({ id: "u1", parent_id: null, branch_group_id: "bg_u1", version_index: 1, role: "user", content: "Sergel?", created_at: "2026-01-01T00:00:01Z" }),
      makeMsg({ id: "a1", parent_id: "u1", branch_group_id: "bg_a1", version_index: 1, role: "assistant", content: "Esomeprazole", created_at: "2026-01-01T00:00:02Z" }),
      makeMsg({ id: "u1_v2", parent_id: null, branch_group_id: "bg_u1", version_index: 2, role: "user", content: "Napa Extra?", created_at: "2026-01-01T00:00:03Z" }),
      makeMsg({ id: "a1_v2", parent_id: "u1_v2", branch_group_id: "bg_a1v2", version_index: 1, role: "assistant", content: "Paracetamol + Caffeine", created_at: "2026-01-01T00:00:04Z" }),
    ];

    // Default selects latest branch (v2)
    const latest = resolveActiveBranch(msgs, {});
    expect(latest.map((e) => e.message.id)).toEqual(["u1_v2", "a1_v2"]);
    expect(latest[0].versions.length).toBe(2);
    expect(latest[0].activeIdx).toBe(1);

    // Switching root fork back to index 0 restores v1 + its reply
    const original = resolveActiveBranch(msgs, { __root__: 0 });
    expect(original.map((e) => e.message.id)).toEqual(["u1", "a1"]);
    expect(original[0].activeIdx).toBe(0);
  });

  it("bridges legacy linear unlinked user turns without false branching", () => {
    const msgs: ChatMessage[] = [
      makeMsg({ id: "u1", parent_id: null, branch_group_id: null, role: "user", content: "Turn 1", created_at: "2026-01-01T00:00:01Z" }),
      makeMsg({ id: "a1", parent_id: "u1", branch_group_id: "bg1", role: "assistant", content: "Reply 1", created_at: "2026-01-01T00:00:02Z" }),
      makeMsg({ id: "u2", parent_id: null, branch_group_id: null, role: "user", content: "Turn 2", created_at: "2026-01-01T00:00:03Z" }),
      makeMsg({ id: "a2", parent_id: "u2", branch_group_id: "bg2", role: "assistant", content: "Reply 2", created_at: "2026-01-01T00:00:04Z" }),
    ];

    const path = resolveActiveBranch(msgs, {});
    expect(path.map((e) => e.message.id)).toEqual(["u1", "a1", "u2", "a2"]);
    expect(path.every((e) => e.versions.length === 1)).toBe(true);
  });
});

