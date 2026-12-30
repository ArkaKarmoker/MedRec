"use client";

import React, { useState } from "react";
import { Check, Copy, Link2, Loader2 } from "lucide-react";
import { sessionsApi } from "@/lib/api";
import { useToast } from "@/lib/toast-context";
import type { ChatSessionSummary } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface ShareModalProps {
  session: ChatSessionSummary | null;
  onClose: () => void;
}

export function ShareModal({ session, onClose }: ShareModalProps) {
  const [creating, setCreating] = useState(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const { showToast } = useToast();

  const handleClose = () => {
    setShareUrl(null);
    onClose();
  };

  const handleCreate = async () => {
    if (!session) return;
    setCreating(true);
    try {
      const res = await sessionsApi.share(session.id);
      setShareUrl(res.share_url);
      showToast("Public share link created!");
    } catch {
      showToast("Failed to create share link.", "error");
    } finally {
      setCreating(false);
    }
  };

  const handleCopy = async () => {
    if (!shareUrl) return;
    await navigator.clipboard.writeText(shareUrl);
    setCopied(true);
    showToast("Share link copied to clipboard!");
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <Dialog open={Boolean(session)} onOpenChange={(isOpen) => !isOpen && handleClose()}>
      <DialogContent className="sm:max-w-md p-5">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Link2 className="h-4 w-4 text-teal-500" />
            Share Conversation
          </DialogTitle>
          <DialogDescription className="pt-1">
            Create a public read-only link for{" "}
            <strong className="text-[var(--text)]">{session?.title}</strong>. Anyone with the link
            can view the conversation and medicine cards. Revoke anytime in Settings &gt; Data.
          </DialogDescription>
        </DialogHeader>

        {!shareUrl ? (
          <div className="mt-3 flex justify-end gap-2">
            <Button variant="outline" onClick={handleClose}>
              Cancel
            </Button>
            <Button disabled={creating} onClick={handleCreate}>
              {creating && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Create Public Link
            </Button>
          </div>
        ) : (
          <div className="mt-3 flex items-center gap-2">
            <Input readOnly value={shareUrl} className="flex-1" />
            <Button onClick={handleCopy}>
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
