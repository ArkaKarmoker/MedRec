"use client";

import React, { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { reviewsApi } from "@/lib/api";
import { useToast } from "@/lib/toast-context";
import type { ReviewItem } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { HalfStarRating } from "./HalfStarRating";

interface ReviewDialogProps {
  open: boolean;
  onClose: () => void;
  brandId: number;
  brandLabel: string;
  genericName?: string;
  existingReview?: { id: number; rating: number; comment: string } | null;
  onSaved: (review: ReviewItem) => void;
}

export function ReviewDialog({
  open,
  onClose,
  brandId,
  brandLabel,
  genericName,
  existingReview = null,
  onSaved,
}: ReviewDialogProps) {
  const { showToast } = useToast();
  const [rating, setRating] = useState<number>(existingReview?.rating ?? 5.0);
  const [comment, setComment] = useState<string>(existingReview?.comment ?? "");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setRating(existingReview?.rating ?? 5.0);
      setComment(existingReview?.comment ?? "");
      setError(null);
    }
  }, [open, existingReview]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = comment.trim();
    if (trimmed.length < 3) {
      setError("Please share at least a brief note (3+ characters).");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const saved = existingReview
        ? await reviewsApi.update(existingReview.id, rating, trimmed)
        : await reviewsApi.create(brandId, rating, trimmed);
      showToast(existingReview ? "Review updated!" : "Review published!");
      onSaved(saved);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save review.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="sm:max-w-md p-5">
        <DialogHeader>
          <DialogTitle>{existingReview ? "Edit Review" : "Write a Review"}</DialogTitle>
          <DialogDescription>
            {brandLabel}
            {genericName ? ` · ${genericName}` : ""}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-medium text-[var(--text)]">
              Rating (0.5 – 5.0 stars)
            </label>
            <div className="flex items-center justify-between rounded-xl border border-[var(--border)] bg-[var(--surface-2)] px-3.5 py-2.5">
              <HalfStarRating value={rating} onChange={setRating} size="lg" showValue />
              <div className="flex items-center gap-1">
                {[0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5].includes(rating) && (
                  <span className="text-[11px] text-[var(--text-muted)]">Tap left/right half</span>
                )}
              </div>
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-[var(--text)]">
              Your Experience
            </label>
            <Textarea
              required
              minLength={3}
              maxLength={2000}
              rows={4}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Share effectiveness, side effects experienced, value for money, or doctor-prescribed notes..."
            />
          </div>

          {error && (
            <p className="rounded-xl border border-red-500/35 bg-red-500/10 px-3 py-2 text-xs text-red-500">
              {error}
            </p>
          )}

          <div className="flex justify-end gap-2 pt-1">
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={submitting || comment.trim().length < 3}>
              {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {existingReview ? "Save Changes" : "Publish Review"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
