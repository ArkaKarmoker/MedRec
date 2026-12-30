"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  ChevronDown,
  ChevronUp,
  ChevronsUpDown,
  Eye,
  FilterX,
  MessageSquare,
  Search,
  Star,
  X,
} from "lucide-react";
import { medicinesApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useToast } from "@/lib/toast-context";
import type { BrandCard, DirectoryFilters } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DataTablePagination } from "@/components/ui/pagination";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { DirectoryHeader } from "@/components/medicines/DirectoryHeader";
import { HalfStarRating } from "@/components/medicines/HalfStarRating";
import { ReviewDialog } from "@/components/medicines/ReviewDialog";
import { SiteFooter } from "@/components/layout/SiteFooter";

type SortCol =
  | "name"
  | "generic_name"
  | "manufacturer"
  | "dosage_form"
  | "unit_price"
  | "average_rating";

const VALID_SORT_COLS = new Set<SortCol>([
  "name",
  "generic_name",
  "manufacturer",
  "dosage_form",
  "unit_price",
  "average_rating",
]);
const VALID_PAGE_SIZES = new Set([10, 20, 50]);

interface DirectoryQueryState {
  q: string;
  medicineType: string;
  dosageForm: string;
  manufacturer: string;
  sortBy: SortCol;
  sortDir: "asc" | "desc";
  page: number;
  pageSize: number;
}

function parseQueryParams(sp: URLSearchParams): DirectoryQueryState {
  const q = (sp.get("q") || "").trim();
  const medicineType = sp.get("type") || "All";
  const dosageForm = sp.get("form") || "All";
  const manufacturer = sp.get("mfr") || "All";

  const rawSort = sp.get("sort") as SortCol | null;
  const sortBy: SortCol = rawSort && VALID_SORT_COLS.has(rawSort) ? rawSort : "name";
  const sortDir: "asc" | "desc" = sp.get("dir") === "desc" ? "desc" : "asc";

  const parsedPage = Number.parseInt(sp.get("page") || "1", 10);
  const page = Number.isFinite(parsedPage) && parsedPage >= 1 ? parsedPage : 1;

  const parsedSize = Number.parseInt(sp.get("size") || "20", 10);
  const pageSize = VALID_PAGE_SIZES.has(parsedSize) ? parsedSize : 20;

  return {
    q,
    medicineType,
    dosageForm,
    manufacturer,
    sortBy,
    sortDir,
    page,
    pageSize,
  };
}

function buildDirectoryUrl(pathname: string, state: DirectoryQueryState): string {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.medicineType !== "All") params.set("type", state.medicineType);
  if (state.dosageForm !== "All") params.set("form", state.dosageForm);
  if (state.manufacturer !== "All") params.set("mfr", state.manufacturer);
  if (state.sortBy !== "name") params.set("sort", state.sortBy);
  if (state.sortDir !== "asc") params.set("dir", state.sortDir);
  if (state.page > 1) params.set("page", String(state.page));
  if (state.pageSize !== 20) params.set("size", String(state.pageSize));
  const qs = params.toString();
  return qs ? `${pathname}?${qs}` : pathname;
}

function MedicinesDirectoryContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { user } = useAuth();
  const { showToast } = useToast();

  // Single source of truth synced to URL (?q=&type=&form=&mfr=&sort=&dir=&page=&size=)
  const queryState = useMemo(
    () => parseQueryParams(new URLSearchParams(searchParams.toString())),
    [searchParams]
  );

  const { q, medicineType, dosageForm, manufacturer, sortBy, sortDir, page, pageSize } =
    queryState;

  const [searchInput, setSearchInput] = useState(q);
  const [items, setItems] = useState<BrandCard[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [hasLoadedOnce, setHasLoadedOnce] = useState(false);
  const [reloadNonce, setReloadNonce] = useState(0);

  const [filters, setFilters] = useState<DirectoryFilters>({
    types: [],
    dosage_forms: [],
    manufacturers: [],
  });
  const [reviewTarget, setReviewTarget] = useState<BrandCard | null>(null);
  const tableTopRef = useRef<HTMLDivElement | null>(null);

  const updateQuery = useCallback(
    (
      patch: Partial<DirectoryQueryState>,
      options: { push?: boolean; resetPage?: boolean } = {}
    ) => {
      const shouldResetPage = options.resetPage ?? patch.page === undefined;
      const nextState: DirectoryQueryState = {
        ...queryState,
        ...patch,
        page: patch.page !== undefined ? patch.page : shouldResetPage ? 1 : queryState.page,
      };
      const url = buildDirectoryUrl(pathname, nextState);
      if (options.push) {
        router.push(url, { scroll: false });
      } else {
        router.replace(url, { scroll: false });
      }
    },
    [pathname, queryState, router]
  );

  // Sync local search input when URL changes via Back/Forward or Reset
  useEffect(() => {
    setSearchInput(q);
  }, [q]);

  // Debounce typing into URL (single atomic query update, resets page to 1)
  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === q) return;
    const t = setTimeout(() => {
      updateQuery({ q: trimmed }, { push: false, resetPage: true });
    }, 320);
    return () => clearTimeout(t);
  }, [searchInput, q, updateQuery]);

  // Load filter options once
  useEffect(() => {
    medicinesApi
      .filters()
      .then(setFilters)
      .catch(() => {});
  }, []);

  // Fetch directory with AbortController to prevent race conditions & stale overwrites
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);

    medicinesApi
      .directory(
        {
          q,
          medicine_type: medicineType,
          dosage_form: dosageForm,
          manufacturer,
          sort_by: sortBy,
          sort_dir: sortDir,
          page,
          page_size: pageSize,
        },
        controller.signal
      )
      .then((res) => {
        if (controller.signal.aborted) return;
        setItems(res.items);
        setTotal(res.total);
        setTotalPages(res.total_pages);
        setHasLoadedOnce(true);

        // If backend clamped an out-of-range ?page=9999, keep URL in sync
        if (res.page !== page) {
          const syncedUrl = buildDirectoryUrl(pathname, {
            ...queryState,
            page: res.page,
          });
          router.replace(syncedUrl, { scroll: false });
        }
      })
      .catch((err) => {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        showToast("Could not load medicine directory.", "error");
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [
    q,
    medicineType,
    dosageForm,
    manufacturer,
    sortBy,
    sortDir,
    page,
    pageSize,
    reloadNonce,
    pathname,
    queryState,
    router,
    showToast,
  ]);

  const handlePageChange = useCallback(
    (nextPage: number) => {
      updateQuery({ page: nextPage }, { push: true, resetPage: false });
      tableTopRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    },
    [updateQuery]
  );

  const toggleSort = (col: SortCol) => {
    if (sortBy === col) {
      updateQuery(
        { sortDir: sortDir === "asc" ? "desc" : "asc" },
        { push: false, resetPage: true }
      );
    } else {
      updateQuery(
        { sortBy: col, sortDir: col === "average_rating" ? "desc" : "asc" },
        { push: false, resetPage: true }
      );
    }
  };

  const renderSortIcon = (col: SortCol) => {
    if (sortBy !== col) return <ChevronsUpDown className="h-3.5 w-3.5 opacity-40" />;
    return sortDir === "asc" ? (
      <ChevronUp className="h-3.5 w-3.5" />
    ) : (
      <ChevronDown className="h-3.5 w-3.5" />
    );
  };

  const hasActiveFilters =
    Boolean(searchInput) ||
    medicineType !== "All" ||
    dosageForm !== "All" ||
    manufacturer !== "All";

  const openAskAi = (med: BrandCard) => {
    const prompt = `Tell me the generic details, BDT price, dosage, side effects, and cheaper alternatives for ${med.name} ${med.strength} (${med.dosage_form}).`;
    router.push(`/chat?q=${encodeURIComponent(prompt)}`);
  };

  const isInitialSkeleton = loading && !hasLoadedOnce;
  const isRefetching = loading && hasLoadedOnce;

  return (
    <div className="min-h-screen bg-[var(--bg)] flex flex-col">
      <DirectoryHeader />

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-7 sm:px-6 space-y-5">
        {/* Page Heading */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-[var(--text)]">
              Medicine Directory &amp; Reviews
            </h1>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Browse, filter, compare prices, and read community ratings across{" "}
              <strong className="text-[var(--text)] font-medium tabular-nums">
                {total.toLocaleString()}
              </strong>{" "}
              verified Bangladesh MedEx medicines.
            </p>
          </div>

          <div className="relative w-full sm:w-80">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
            <Input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search brand, generic, or company..."
              aria-label="Search medicines"
              className="bg-[var(--surface)] pl-9 pr-8"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput("");
                  updateQuery({ q: "" }, { push: false, resetPage: true });
                }}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer"
                aria-label="Clear search"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Filter Controls (shadcn Radix Select) */}
        <div
          ref={tableTopRef}
          className="scroll-mt-20 flex flex-wrap items-center justify-between gap-2.5"
        >
          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={medicineType}
              onValueChange={(val) =>
                updateQuery({ medicineType: val }, { push: false, resetPage: true })
              }
            >
              <SelectTrigger aria-label="Filter by medicine type" className="min-w-[130px]">
                <SelectValue placeholder="All Types" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="All">All Types</SelectItem>
                {filters.types.map((t) => (
                  <SelectItem key={t} value={t}>
                    {t}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            <Select
              value={dosageForm}
              onValueChange={(val) =>
                updateQuery({ dosageForm: val }, { push: false, resetPage: true })
              }
            >
              <SelectTrigger aria-label="Filter by dosage form" className="w-[175px]">
                <SelectValue placeholder="All Dosage Forms" />
              </SelectTrigger>
              <SelectContent className="w-56">
                <SelectItem value="All">All Dosage Forms</SelectItem>
                {filters.dosage_forms.map((df) => (
                  <SelectItem key={df} value={df}>
                    {df}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            <Select
              value={manufacturer}
              onValueChange={(val) =>
                updateQuery({ manufacturer: val }, { push: false, resetPage: true })
              }
            >
              <SelectTrigger aria-label="Filter by manufacturer" className="w-[195px]">
                <SelectValue placeholder="All Manufacturers" />
              </SelectTrigger>
              <SelectContent className="w-64">
                <SelectItem value="All">All Manufacturers</SelectItem>
                {filters.manufacturers.map((m) => (
                  <SelectItem key={m} value={m}>
                    {m}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            {hasActiveFilters && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSearchInput("");
                  updateQuery(
                    {
                      q: "",
                      medicineType: "All",
                      dosageForm: "All",
                      manufacturer: "All",
                    },
                    { push: false, resetPage: true }
                  );
                }}
              >
                <FilterX className="h-3.5 w-3.5" />
                Reset
              </Button>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
            <span>Rows</span>
            <Select
              value={String(pageSize)}
              onValueChange={(val) =>
                updateQuery({ pageSize: Number(val) }, { push: false, resetPage: true })
              }
            >
              <SelectTrigger aria-label="Rows per page" className="w-[72px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent className="min-w-[72px]">
                <SelectItem value="10">10</SelectItem>
                <SelectItem value="20">20</SelectItem>
                <SelectItem value="50">50</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        {/* Desktop Table (keeps previous rows during page switch for zero layout jump) */}
        <div className="hidden md:block relative overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--surface)]">
          {isRefetching && (
            <div
              aria-hidden
              className="absolute inset-x-0 top-0 z-10 h-0.5 bg-[var(--accent)]/80 animate-pulse"
            />
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border)] bg-[var(--surface-2)]/70 text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                  <th className="px-4 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("name")}
                      className="inline-flex items-center gap-1 hover:text-[var(--text)] cursor-pointer"
                    >
                      Medicine {renderSortIcon("name")}
                    </button>
                  </th>
                  <th className="px-4 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("generic_name")}
                      className="inline-flex items-center gap-1 hover:text-[var(--text)] cursor-pointer"
                    >
                      Generic {renderSortIcon("generic_name")}
                    </button>
                  </th>
                  <th className="px-4 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("manufacturer")}
                      className="inline-flex items-center gap-1 hover:text-[var(--text)] cursor-pointer"
                    >
                      Manufacturer {renderSortIcon("manufacturer")}
                    </button>
                  </th>
                  <th className="px-4 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("unit_price")}
                      className="inline-flex items-center gap-1 hover:text-[var(--text)] cursor-pointer"
                    >
                      Unit Price {renderSortIcon("unit_price")}
                    </button>
                  </th>
                  <th className="px-4 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("average_rating")}
                      className="inline-flex items-center gap-1 hover:text-[var(--text)] cursor-pointer"
                    >
                      Rating {renderSortIcon("average_rating")}
                    </button>
                  </th>
                  <th className="px-4 py-3 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody
                className={`divide-y divide-[var(--border)] transition-opacity duration-150 ${
                  isRefetching ? "opacity-55 pointer-events-none" : "opacity-100"
                }`}
              >
                {isInitialSkeleton ? (
                  Array.from({ length: 8 }).map((_, idx) => (
                    <tr key={idx} className="animate-pulse">
                      <td colSpan={6} className="px-4 py-3.5">
                        <div className="h-4 w-full rounded bg-[var(--surface-2)]" />
                      </td>
                    </tr>
                  ))
                ) : items.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-12 text-center text-[var(--text-muted)]">
                      No medicines matched your search filters.
                    </td>
                  </tr>
                ) : (
                  items.map((med) => (
                    <tr
                      key={med.id}
                      className="hover:bg-[var(--surface-2)]/50 transition-colors"
                    >
                      <td className="px-4 py-3">
                        <Link
                          href={`/medicines/${med.id}`}
                          className="font-semibold text-[var(--text)] hover:text-[var(--accent-text)] transition-colors"
                        >
                          {med.name}
                        </Link>
                        <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
                          {med.strength && <span>{med.strength}</span>}
                          {med.strength && med.dosage_form && <span>·</span>}
                          {med.dosage_form && <span>{med.dosage_form}</span>}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-[var(--accent-text)] font-medium max-w-[200px] truncate">
                        {med.generic_name}
                      </td>
                      <td className="px-4 py-3 text-[var(--text-muted)] max-w-[190px] truncate">
                        {med.manufacturer_name}
                      </td>
                      <td className="px-4 py-3 font-semibold tabular-nums text-[var(--text)] whitespace-nowrap">
                        {med.unit_price_raw || "—"}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {med.review_count && med.review_count > 0 && med.average_rating != null ? (
                          <div className="inline-flex items-center gap-1.5">
                            <HalfStarRating value={med.average_rating} size="sm" />
                            <span className="font-semibold tabular-nums text-[var(--text)]">
                              {med.average_rating.toFixed(1)}
                            </span>
                            <span className="text-[11px] text-[var(--text-muted)]">
                              ({med.review_count})
                            </span>
                          </div>
                        ) : (
                          <span className="text-[11px] text-[var(--text-muted)]">No reviews</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <Link
                            href={`/medicines/${med.id}`}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11px] font-medium text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors"
                          >
                            <Eye className="h-3 w-3" />
                            Details
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              if (!user) {
                                showToast("Sign in to write a medicine review.", "info");
                                router.push("/login");
                                return;
                              }
                              setReviewTarget(med);
                            }}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 py-1 text-[11px] font-medium text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
                          >
                            <Star className="h-3 w-3 text-amber-400" />
                            Review
                          </button>
                          <button
                            type="button"
                            onClick={() => openAskAi(med)}
                            className="inline-flex items-center gap-1 rounded-lg bg-[var(--surface-2)] px-2.5 py-1 text-[11px] font-medium text-[var(--text)] hover:bg-[var(--border)] transition-colors cursor-pointer"
                          >
                            <MessageSquare className="h-3 w-3" />
                            Ask AI
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Mobile Cards (keeps previous cards dimmed during page transitions) */}
        <div
          className={`md:hidden space-y-2.5 transition-opacity duration-150 ${
            isRefetching ? "opacity-55 pointer-events-none" : "opacity-100"
          }`}
        >
          {isInitialSkeleton ? (
            Array.from({ length: 5 }).map((_, idx) => (
              <div
                key={idx}
                className="h-28 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 animate-pulse"
              />
            ))
          ) : items.length === 0 ? (
            <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-8 text-center text-xs text-[var(--text-muted)]">
              No medicines matched your search filters.
            </div>
          ) : (
            items.map((med) => (
              <div
                key={med.id}
                className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-3.5 space-y-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <Link
                      href={`/medicines/${med.id}`}
                      className="text-sm font-semibold text-[var(--text)] hover:text-[var(--accent-text)]"
                    >
                      {med.name}
                    </Link>
                    <p className="text-xs font-medium text-[var(--accent-text)] truncate">
                      {med.generic_name}
                    </p>
                    <p className="text-[11px] text-[var(--text-muted)] truncate">
                      {med.manufacturer_name}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs font-semibold tabular-nums text-[var(--text)]">
                    {med.unit_price_raw || "—"}
                  </span>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    {med.strength && <Badge>{med.strength}</Badge>}
                    {med.dosage_form && <Badge variant="secondary">{med.dosage_form}</Badge>}
                  </div>
                  {med.review_count && med.review_count > 0 && med.average_rating != null ? (
                    <div className="inline-flex items-center gap-1 text-[11px]">
                      <HalfStarRating value={med.average_rating} size="sm" />
                      <span className="font-semibold text-[var(--text)]">
                        {med.average_rating.toFixed(1)}
                      </span>
                      <span className="text-[var(--text-muted)]">({med.review_count})</span>
                    </div>
                  ) : null}
                </div>

                <div className="flex items-center gap-1.5 pt-1 border-t border-[var(--border)]/70">
                  <Link
                    href={`/medicines/${med.id}`}
                    className="flex-1 text-center rounded-lg border border-[var(--border)] py-1.5 text-xs font-medium text-[var(--text)]"
                  >
                    Details
                  </Link>
                  <button
                    type="button"
                    onClick={() => {
                      if (!user) {
                        router.push("/login");
                        return;
                      }
                      setReviewTarget(med);
                    }}
                    className="flex-1 rounded-lg border border-[var(--border)] py-1.5 text-xs font-medium text-[var(--text)] cursor-pointer"
                  >
                    Review
                  </button>
                  <button
                    type="button"
                    onClick={() => openAskAi(med)}
                    className="flex-1 rounded-lg bg-[var(--surface-2)] py-1.5 text-xs font-medium text-[var(--text)] cursor-pointer"
                  >
                    Ask AI
                  </button>
                </div>
              </div>
            ))
          )}
        </div>

        {/* Reusable shadcn DataTablePagination */}
        <DataTablePagination
          page={page}
          pageSize={pageSize}
          total={total}
          totalPages={totalPages}
          loading={loading}
          itemLabel="medicines"
          onPageChange={handlePageChange}
        />
      </main>

      <SiteFooter />

      {reviewTarget && (
        <ReviewDialog
          open={Boolean(reviewTarget)}
          onClose={() => setReviewTarget(null)}
          brandId={reviewTarget.id}
          brandLabel={`${reviewTarget.name} ${reviewTarget.strength}`.trim()}
          genericName={reviewTarget.generic_name}
          onSaved={() => setReloadNonce((n) => n + 1)}
        />
      )}
    </div>
  );
}

export default function MedicinesDirectoryPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[var(--bg)] flex flex-col">
          <DirectoryHeader />
          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-7 sm:px-6">
            <div className="h-96 rounded-2xl border border-[var(--border)] bg-[var(--surface)] animate-pulse" />
          </main>
        </div>
      }
    >
      <MedicinesDirectoryContent />
    </Suspense>
  );
}
