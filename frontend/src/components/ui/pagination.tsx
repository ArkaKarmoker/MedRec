"use client";

import * as React from "react";
import {
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  MoreHorizontal,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";

export type PaginationToken = number | "ellipsis-left" | "ellipsis-right";

/**
 * Generates a compact, constant-width sliding window of page tokens with smart ellipsis.
 * Examples (siblingCount=1, totalPages=1275):
 *   page 1   -> [1, 2, 3, 4, 5, "ellipsis-right", 1275]
 *   page 5   -> [1, "ellipsis-left", 4, 5, 6, "ellipsis-right", 1275]
 *   page 1274 -> [1, "ellipsis-left", 1271, 1272, 1273, 1274, 1275]
 */
export function getPaginationRange(
  currentPage: number,
  totalPages: number,
  siblingCount = 1
): PaginationToken[] {
  const safeTotal = Math.max(1, Math.floor(totalPages));
  const safeCurrent = Math.min(Math.max(1, Math.floor(currentPage)), safeTotal);
  const totalSlots = siblingCount * 2 + 5;

  if (safeTotal <= totalSlots) {
    return Array.from({ length: safeTotal }, (_, i) => i + 1);
  }

  const leftSibling = Math.max(safeCurrent - siblingCount, 1);
  const rightSibling = Math.min(safeCurrent + siblingCount, safeTotal);

  const showLeftEllipsis = leftSibling > 2;
  const showRightEllipsis = rightSibling < safeTotal - 1;

  if (!showLeftEllipsis && showRightEllipsis) {
    const leftCount = 3 + siblingCount * 2;
    const leftRange = Array.from({ length: leftCount }, (_, i) => i + 1);
    return [...leftRange, "ellipsis-right", safeTotal];
  }

  if (showLeftEllipsis && !showRightEllipsis) {
    const rightCount = 3 + siblingCount * 2;
    const start = safeTotal - rightCount + 1;
    const rightRange = Array.from({ length: rightCount }, (_, i) => start + i);
    return [1, "ellipsis-left", ...rightRange];
  }

  const middleRange = Array.from(
    { length: rightSibling - leftSibling + 1 },
    (_, i) => leftSibling + i
  );
  return [1, "ellipsis-left", ...middleRange, "ellipsis-right", safeTotal];
}

export function Pagination({
  className,
  ...props
}: React.ComponentProps<"nav">) {
  return (
    <nav
      role="navigation"
      aria-label="Pagination"
      className={cn("flex items-center", className)}
      {...props}
    />
  );
}

export function PaginationContent({
  className,
  ...props
}: React.ComponentProps<"ul">) {
  return (
    <ul
      className={cn("flex flex-row items-center gap-1", className)}
      {...props}
    />
  );
}

export function PaginationItem({
  className,
  ...props
}: React.ComponentProps<"li">) {
  return <li className={cn("list-none", className)} {...props} />;
}

export interface PaginationButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  isActive?: boolean;
  size?: "icon" | "default";
}

export function PaginationButton({
  className,
  isActive = false,
  size = "icon",
  ...props
}: PaginationButtonProps) {
  return (
    <button
      type="button"
      aria-current={isActive ? "page" : undefined}
      className={cn(
        "inline-flex items-center justify-center rounded-xl text-xs font-medium tabular-nums transition-colors cursor-pointer select-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--border-strong)] disabled:pointer-events-none disabled:opacity-40",
        size === "icon" ? "h-8 min-w-8 px-2" : "h-8 px-2.5 gap-1",
        isActive
          ? "bg-[var(--btn-primary-bg)] text-[var(--btn-primary-fg)] font-semibold shadow-xs"
          : "border border-[var(--border)] bg-[var(--surface)] text-[var(--text)] hover:bg-[var(--surface-2)] hover:border-[var(--border-strong)]",
        className
      )}
      {...props}
    />
  );
}

export function PaginationEllipsis({
  className,
  ...props
}: React.ComponentProps<"span">) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex h-8 w-7 items-center justify-center text-[var(--text-muted)]",
        className
      )}
      {...props}
    >
      <MoreHorizontal className="h-3.5 w-3.5" />
      <span className="sr-only">More pages</span>
    </span>
  );
}

export interface DataTablePaginationProps {
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  loading?: boolean;
  itemLabel?: string;
  onPageChange: (nextPage: number) => void;
  className?: string;
}

export function DataTablePagination({
  page,
  pageSize,
  total,
  totalPages,
  loading = false,
  itemLabel = "results",
  onPageChange,
  className,
}: DataTablePaginationProps) {
  const [jumpValue, setJumpValue] = React.useState("");

  const safeTotalPages = Math.max(1, totalPages);
  const safePage = Math.min(Math.max(1, page), safeTotalPages);
  const startItem = total === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const endItem = total === 0 ? 0 : Math.min(safePage * pageSize, total);

  const tokens = React.useMemo(
    () => getPaginationRange(safePage, safeTotalPages, 1),
    [safePage, safeTotalPages]
  );

  const goTo = (target: number) => {
    const clamped = Math.min(Math.max(1, target), safeTotalPages);
    if (clamped !== safePage) {
      onPageChange(clamped);
    }
  };

  const handleJumpSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = Number.parseInt(jumpValue.trim(), 10);
    if (!Number.isNaN(parsed)) {
      goTo(parsed);
    }
    setJumpValue("");
  };

  return (
    <div
      className={cn(
        "flex flex-col gap-3 pt-1 sm:flex-row sm:items-center sm:justify-between text-xs text-[var(--text-muted)]",
        className
      )}
    >
      {/* Left: Exact Item Range */}
      <div className="tabular-nums">
        {total > 0 ? (
          <>
            Showing{" "}
            <strong className="font-semibold text-[var(--text)]">
              {startItem.toLocaleString()}–{endItem.toLocaleString()}
            </strong>{" "}
            of{" "}
            <strong className="font-semibold text-[var(--text)]">
              {total.toLocaleString()}
            </strong>{" "}
            {itemLabel}
          </>
        ) : (
          <>Showing 0 {itemLabel}</>
        )}
      </div>

      {/* Right: Controls + Numbered Pages + Optional Jump-to-Page */}
      <div className="flex flex-wrap items-center justify-between gap-2 sm:justify-end">
        <Pagination>
          <PaginationContent>
            {/* First page */}
            <PaginationItem>
              <PaginationButton
                aria-label="Go to first page"
                title="First page"
                disabled={safePage <= 1 || loading}
                onClick={() => goTo(1)}
              >
                <ChevronsLeft className="h-3.5 w-3.5" />
              </PaginationButton>
            </PaginationItem>

            {/* Previous page */}
            <PaginationItem>
              <PaginationButton
                size="default"
                aria-label="Go to previous page"
                disabled={safePage <= 1 || loading}
                onClick={() => goTo(safePage - 1)}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Prev</span>
              </PaginationButton>
            </PaginationItem>

            {/* Desktop numbered pages with ellipsis */}
            {tokens.map((token) =>
              typeof token === "number" ? (
                <PaginationItem key={token} className="hidden sm:inline-flex">
                  <PaginationButton
                    isActive={token === safePage}
                    disabled={loading && token !== safePage}
                    aria-label={`Page ${token}`}
                    onClick={() => goTo(token)}
                  >
                    {token.toLocaleString()}
                  </PaginationButton>
                </PaginationItem>
              ) : (
                <PaginationItem key={token} className="hidden sm:inline-flex">
                  <PaginationEllipsis />
                </PaginationItem>
              )
            )}

            {/* Mobile compact indicator */}
            <PaginationItem className="inline-flex sm:hidden px-2 text-xs tabular-nums text-[var(--text)] font-medium">
              {safePage.toLocaleString()} / {safeTotalPages.toLocaleString()}
            </PaginationItem>

            {/* Next page */}
            <PaginationItem>
              <PaginationButton
                size="default"
                aria-label="Go to next page"
                disabled={safePage >= safeTotalPages || loading}
                onClick={() => goTo(safePage + 1)}
              >
                <span className="hidden sm:inline">Next</span>
                <ChevronRight className="h-3.5 w-3.5" />
              </PaginationButton>
            </PaginationItem>

            {/* Last page */}
            <PaginationItem>
              <PaginationButton
                aria-label="Go to last page"
                title="Last page"
                disabled={safePage >= safeTotalPages || loading}
                onClick={() => goTo(safeTotalPages)}
              >
                <ChevronsRight className="h-3.5 w-3.5" />
              </PaginationButton>
            </PaginationItem>
          </PaginationContent>
        </Pagination>

        {/* Compact Jump-to-page input when many pages exist */}
        {safeTotalPages > 7 && (
          <form
            onSubmit={handleJumpSubmit}
            className="hidden lg:flex items-center gap-1.5 pl-1 border-l border-[var(--border)]"
          >
            <label
              htmlFor="pagination-jump-input"
              className="text-[11px] text-[var(--text-muted)] whitespace-nowrap"
            >
              Go to
            </label>
            <Input
              id="pagination-jump-input"
              type="text"
              inputMode="numeric"
              pattern="[0-9]*"
              value={jumpValue}
              onChange={(e) => setJumpValue(e.target.value.replace(/[^0-9]/g, ""))}
              placeholder={String(safePage)}
              aria-label="Jump to page number"
              disabled={loading}
              className="h-8 w-16 px-2 py-1 text-center text-xs tabular-nums bg-[var(--surface)]"
            />
          </form>
        )}
      </div>
    </div>
  );
}
