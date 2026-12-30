"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  Building2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  Loader2,
  MessageSquare,
  Pencil,
  Pill,
  Star,
  Trash2,
} from "lucide-react";
import { medicinesApi, reviewsApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useToast } from "@/lib/toast-context";
import type { BrandDetail, ReviewItem } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { AlternateBrandsTable } from "@/components/chat/AlternateBrandsTable";
import { DirectoryHeader } from "@/components/medicines/DirectoryHeader";
import { HalfStarRating } from "@/components/medicines/HalfStarRating";
import { ReviewDialog } from "@/components/medicines/ReviewDialog";
import { SiteFooter } from "@/components/layout/SiteFooter";

const PRIMARY_SECTIONS: Array<{ key: keyof BrandDetail; label: string }> = [
  { key: "description", label: "Overview" },
  { key: "indications", label: "Indications" },
  { key: "dosage_administration", label: "Dosage & Administration" },
  { key: "side_effects", label: "Side Effects" },
];

const ADVANCED_SECTIONS: Array<{ key: keyof BrandDetail; label: string }> = [
  { key: "pharmacology", label: "Pharmacology" },
  { key: "interaction", label: "Drug Interactions" },
  { key: "contraindications", label: "Contraindications" },
  { key: "pregnancy_lactation", label: "Pregnancy & Lactation" },
  { key: "precautions_warnings", label: "Precautions & Warnings" },
  { key: "special_populations", label: "Use in Special Populations" },
  { key: "overdose_effects", label: "Overdose Effects" },
  { key: "storage_conditions", label: "Storage Conditions" },
  { key: "reconstitution", label: "Reconstitution" },
  { key: "chemical_structure", label: "Chemical Structure" },
];

export default function MedicineDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { user } = useAuth();
  const { showToast } = useToast();
  const brandId = params?.id;

  const [detail, setDetail] = useState<BrandDetail | null>(null);
  const [reviews, setReviews] = useState<ReviewItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [imgError, setImgError] = useState(false);
  const [showFullMonograph, setShowFullMonograph] = useState(false);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingReview, setEditingReview] = useState<ReviewItem | null>(null);

  const loadAll = useCallback(async () => {
    if (!brandId) return;
    setLoading(true);
    try {
      const [d, revList] = await Promise.all([
        medicinesApi.brandDetail(brandId),
        reviewsApi.listForBrand(brandId, 1, 30),
      ]);
      setDetail(d);
      setReviews(revList.items);
    } catch {
      setDetail(null);
    } finally {
      setLoading(false);
    }
  }, [brandId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleDeleteReview = async (reviewId: number) => {
    try {
      await reviewsApi.remove(reviewId);
      showToast("Review deleted.");
      await loadAll();
    } catch {
      showToast("Failed to delete review.", "error");
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-[var(--bg)] flex flex-col">
        <DirectoryHeader />
        <div className="flex flex-1 items-center justify-center">
          <Loader2 className="h-6 w-6 animate-spin text-[var(--text-muted)]" />
        </div>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="min-h-screen bg-[var(--bg)] flex flex-col">
        <DirectoryHeader />
        <div className="mx-auto max-w-2xl px-4 py-16 text-center space-y-3">
          <h1 className="text-lg font-semibold text-[var(--text)]">Medicine not found</h1>
          <Link
            href="/medicines"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--accent-text)] hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Directory
          </Link>
        </div>
      </div>
    );
  }

  const askPrompt = `Give me clinical guidance, dosage, side effects, and cheaper alternatives for ${detail.name} ${detail.strength} (${detail.generic_name}).`;
  const hasAdvanced =
    ADVANCED_SECTIONS.some((s) => Boolean(detail[s.key])) ||
    detail.common_questions.length > 0 ||
    detail.innovators_monograph.length > 0;

  return (
    <div className="min-h-screen bg-[var(--bg)] flex flex-col">
      <DirectoryHeader />

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-7 sm:px-6 space-y-7">
        <div>
          <Link
            href="/medicines"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--text-muted)] hover:text-[var(--text)] transition-colors"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Medicine Directory
          </Link>
        </div>

        {/* Hero Overview Card */}
        <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 space-y-5">
          <div className="flex flex-col gap-5 sm:flex-row">
            {/* Pack Thumbnail */}
            <div className="h-28 w-28 sm:h-32 sm:w-32 shrink-0 overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--surface-2)] flex items-center justify-center">
              {detail.pack_image_url && !imgError ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={detail.pack_image_url}
                  alt={detail.name}
                  className="h-full w-full object-cover"
                  referrerPolicy="no-referrer"
                  onError={() => setImgError(true)}
                />
              ) : (
                <Pill className="h-8 w-8 text-[var(--text-muted)]/50" />
              )}
            </div>

            <div className="min-w-0 flex-1 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h1 className="text-2xl font-semibold tracking-tight text-[var(--text)]">
                      {detail.name}
                    </h1>
                    {detail.strength && <Badge>{detail.strength}</Badge>}
                    {detail.dosage_form && <Badge variant="secondary">{detail.dosage_form}</Badge>}
                    {detail.medicine_type && (
                      <Badge variant="outline">{detail.medicine_type}</Badge>
                    )}
                  </div>
                  <p className="mt-1 text-sm font-medium text-[var(--accent-text)]">
                    {detail.generic_name}
                  </p>
                  <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-[var(--text-muted)]">
                    <span className="inline-flex items-center gap-1.5">
                      <Building2 className="h-3.5 w-3.5" />
                      {detail.manufacturer_name}
                    </span>
                    {detail.therapeutic_class && (
                      <span>· {detail.therapeutic_class}</span>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    size="sm"
                    onClick={() => router.push(`/chat?q=${encodeURIComponent(askPrompt)}`)}
                  >
                    <MessageSquare className="h-3.5 w-3.5" />
                    Ask MedRec AI
                  </Button>
                  {detail.medex_url && (
                    <a
                      href={detail.medex_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 text-xs font-medium text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors"
                    >
                      MedEx
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              </div>

              {/* Pricing + Rating Strip */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 rounded-xl bg-[var(--surface-2)] p-3 text-xs">
                <div>
                  <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] block">
                    Unit Price
                  </span>
                  <span className="mt-0.5 block font-semibold tabular-nums text-[var(--text)]">
                    {detail.unit_price_raw || "N/A"}
                  </span>
                </div>
                <div>
                  <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] block">
                    Strip Price
                  </span>
                  <span className="mt-0.5 block font-semibold tabular-nums text-[var(--text)]">
                    {detail.strip_price_raw || "N/A"}
                  </span>
                </div>
                <div>
                  <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] block">
                    Pack Info
                  </span>
                  <span className="mt-0.5 block font-medium text-[var(--text)] truncate">
                    {detail.pack_size_info || "—"}
                  </span>
                </div>
                <div>
                  <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] block">
                    Community Rating
                  </span>
                  <div className="mt-0.5 flex items-center gap-1.5">
                    {detail.rating_summary.review_count > 0 &&
                    detail.rating_summary.average_rating != null ? (
                      <>
                        <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                        <span className="font-semibold tabular-nums text-[var(--text)]">
                          {detail.rating_summary.average_rating.toFixed(1)}
                        </span>
                        <span className="text-[11px] text-[var(--text-muted)]">
                          ({detail.rating_summary.review_count})
                        </span>
                      </>
                    ) : (
                      <span className="text-[var(--text-muted)]">No reviews yet</span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Same-Generic Cheaper Alternatives */}
        {detail.alternate_brands.length > 0 && (
          <AlternateBrandsTable
            data={{
              generic_name: detail.generic_name,
              dosage_form: detail.dosage_form,
              total_found: detail.alternate_count,
              items: detail.alternate_brands,
            }}
            highlightBrandId={detail.id}
          />
        )}

        {/* Clinical Monograph */}
        <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 space-y-5">
          <div className="border-b border-[var(--border)] pb-3">
            <h2 className="text-base font-semibold text-[var(--text)]">Clinical Monograph</h2>
            <p className="text-xs text-[var(--text-muted)]">
              Verified prescribing information for {detail.generic_name}
            </p>
          </div>

          <div className="space-y-5">
            {PRIMARY_SECTIONS.map(({ key, label }) => {
              const val = String(detail[key] || "").trim();
              if (!val) return null;
              return (
                <div key={key} className="space-y-1.5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    {label}
                  </h3>
                  <p className="text-sm leading-relaxed text-[var(--text)] whitespace-pre-line">
                    {val}
                  </p>
                </div>
              );
            })}

            {showFullMonograph && (
              <>
                {ADVANCED_SECTIONS.map(({ key, label }) => {
                  const val = String(detail[key] || "").trim();
                  if (!val) return null;
                  return (
                    <div
                      key={key}
                      className="space-y-1.5 border-t border-[var(--border)]/70 pt-4"
                    >
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                        {label}
                      </h3>
                      <p className="text-sm leading-relaxed text-[var(--text)] whitespace-pre-line">
                        {val}
                      </p>
                    </div>
                  );
                })}

                {detail.common_questions.length > 0 && (
                  <div className="space-y-2.5 border-t border-[var(--border)]/70 pt-4">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                      Common Questions
                    </h3>
                    <div className="space-y-2.5">
                      {detail.common_questions.map((qa, idx) => (
                        <div
                          key={idx}
                          className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/50 p-3 text-xs space-y-1"
                        >
                          <p className="font-semibold text-[var(--text)]">
                            {String(qa.question || qa.q || "")}
                          </p>
                          <p className="text-[var(--text-muted)] leading-relaxed">
                            {String(qa.answer || qa.a || "")}
                          </p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {detail.innovators_monograph.length > 0 && (
                  <div className="space-y-2 border-t border-[var(--border)]/70 pt-4">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                      Innovator&apos;s Monograph
                    </h3>
                    <div className="flex flex-wrap gap-2">
                      {detail.innovators_monograph.map((url, idx) => (
                        <a
                          key={idx}
                          href={url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-1.5 text-xs font-medium text-[var(--text)] hover:border-[var(--border-strong)]"
                        >
                          <FileText className="h-3.5 w-3.5 text-[var(--accent-text)]" />
                          <span>Reference PDF {idx + 1}</span>
                          <ExternalLink className="h-3 w-3 opacity-60" />
                        </a>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}

            {hasAdvanced && (
              <div className="pt-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setShowFullMonograph((v) => !v)}
                  className="rounded-full"
                >
                  {showFullMonograph ? (
                    <>
                      <ChevronUp className="h-3.5 w-3.5" />
                      Show Less Clinical Info
                    </>
                  ) : (
                    <>
                      <ChevronDown className="h-3.5 w-3.5" />
                      Show Full Prescribing Monograph
                    </>
                  )}
                </Button>
              </div>
            )}
          </div>
        </section>

        {/* Community Reviews & Rating Breakdown */}
        <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-5 sm:p-6 space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-4">
            <div>
              <h2 className="text-base font-semibold text-[var(--text)]">
                Community Reviews ({detail.rating_summary.review_count})
              </h2>
              <p className="text-xs text-[var(--text-muted)]">
                Real patient &amp; pharmacist ratings (0.5 – 5.0 stars)
              </p>
            </div>

            {user ? (
              detail.my_review ? (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setEditingReview(detail.my_review);
                    setDialogOpen(true);
                  }}
                >
                  <Pencil className="h-3.5 w-3.5" />
                  Edit Your Review
                </Button>
              ) : (
                <Button
                  size="sm"
                  onClick={() => {
                    setEditingReview(null);
                    setDialogOpen(true);
                  }}
                >
                  <Star className="h-3.5 w-3.5" />
                  Write a Review
                </Button>
              )
            ) : (
              <Button variant="outline" size="sm" onClick={() => router.push("/login")}>
                Sign in to Review
              </Button>
            )}
          </div>

          {/* Rating Distribution */}
          {detail.rating_summary.review_count > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-5 rounded-xl bg-[var(--surface-2)]/60 p-4">
              <div className="flex flex-col items-center justify-center text-center">
                <span className="text-3xl font-bold tabular-nums text-[var(--text)]">
                  {detail.rating_summary.average_rating?.toFixed(1)}
                </span>
                <HalfStarRating
                  value={detail.rating_summary.average_rating || 0}
                  size="md"
                  className="mt-1"
                />
                <span className="mt-1 text-[11px] text-[var(--text-muted)]">
                  {detail.rating_summary.review_count}{" "}
                  {detail.rating_summary.review_count === 1 ? "review" : "reviews"}
                </span>
              </div>

              <div className="sm:col-span-2 space-y-1.5 justify-center flex flex-col">
                {["5", "4", "3", "2", "1"].map((bucket) => {
                  const cnt = detail.rating_summary.distribution[bucket] || 0;
                  const pct = detail.rating_summary.review_count
                    ? Math.round((cnt / detail.rating_summary.review_count) * 100)
                    : 0;
                  return (
                    <div key={bucket} className="flex items-center gap-2.5 text-xs">
                      <span className="w-7 text-right font-medium text-[var(--text-muted)]">
                        {bucket}★
                      </span>
                      <div className="h-2 flex-1 overflow-hidden rounded-full bg-[var(--border)]">
                        <div
                          className="h-full rounded-full bg-amber-400 transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span className="w-8 tabular-nums text-[11px] text-[var(--text-muted)]">
                        {cnt}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Reviews List */}
          {reviews.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--border)] py-10 text-center text-xs text-[var(--text-muted)]">
              No community reviews yet for {detail.name}. Be the first to share your experience!
            </div>
          ) : (
            <div className="space-y-3">
              {reviews.map((rev) => (
                <article
                  key={rev.id}
                  className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-4 space-y-2"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--surface-2)] text-xs font-semibold text-[var(--text)]">
                        {rev.author.initial}
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-[var(--text)]">
                          {rev.author.display_name}
                          {rev.is_owner && (
                            <span className="ml-1.5 text-[10px] font-normal text-[var(--text-muted)]">
                              (You)
                            </span>
                          )}
                        </p>
                        <div className="mt-0.5 flex items-center gap-2">
                          <HalfStarRating value={rev.rating} size="sm" showValue />
                          <span className="text-[11px] text-[var(--text-muted)]">
                            · {new Date(rev.created_at).toLocaleDateString()}
                          </span>
                        </div>
                      </div>
                    </div>

                    {rev.is_owner && (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingReview(rev);
                            setDialogOpen(true);
                          }}
                          className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
                          aria-label="Edit review"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteReview(rev.id)}
                          className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-red-500/10 hover:text-red-500 cursor-pointer"
                          aria-label="Delete review"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                  <p className="text-sm leading-relaxed text-[var(--text)] whitespace-pre-line">
                    {rev.comment}
                  </p>
                </article>
              ))}
            </div>
          )}
        </section>
      </main>

      <SiteFooter />

      <ReviewDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        brandId={detail.id}
        brandLabel={`${detail.name} ${detail.strength}`.trim()}
        genericName={detail.generic_name}
        existingReview={
          editingReview
            ? {
                id: editingReview.id,
                rating: editingReview.rating,
                comment: editingReview.comment,
              }
            : null
        }
        onSaved={() => loadAll()}
      />
    </div>
  );
}
