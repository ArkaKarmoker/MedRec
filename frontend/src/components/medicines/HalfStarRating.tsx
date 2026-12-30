"use client";

import React, { useState } from "react";
import { Star } from "lucide-react";
import { cn } from "@/lib/utils";

interface HalfStarRatingProps {
  value: number;
  onChange?: (val: number) => void;
  size?: "sm" | "md" | "lg";
  showValue?: boolean;
  className?: string;
}

const SIZE_MAP = {
  sm: "h-3.5 w-3.5",
  md: "h-4.5 w-4.5",
  lg: "h-6 w-6",
};

/**
 * 0.5-5.0 Half-Star Rating component supporting both read-only display and interactive picker.
 */
export function HalfStarRating({
  value,
  onChange,
  size = "sm",
  showValue = false,
  className,
}: HalfStarRatingProps) {
  const [hoverVal, setHoverVal] = useState<number | null>(null);
  const interactive = Boolean(onChange);
  const displayed = hoverVal ?? value;
  const iconCls = SIZE_MAP[size];

  const computeHalfValue = (star: number, e: React.MouseEvent<HTMLButtonElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const isLeftHalf = e.clientX - rect.left <= rect.width / 2;
    return isLeftHalf ? star - 0.5 : star;
  };

  return (
    <div
      className={cn("inline-flex items-center gap-0.5", className)}
      onMouseLeave={() => interactive && setHoverVal(null)}
    >
      {[1, 2, 3, 4, 5].map((star) => {
        const isFull = displayed >= star;
        const isHalf = !isFull && displayed >= star - 0.5;

        const starVisual = (
          <span className={cn("relative inline-flex", iconCls)}>
            <Star className={cn(iconCls, "text-[var(--border-strong)]")} />
            {isFull && (
              <Star
                className={cn(
                  iconCls,
                  "absolute inset-0 fill-amber-400 text-amber-400"
                )}
              />
            )}
            {isHalf && (
              <span className="absolute inset-0 overflow-hidden w-1/2">
                <Star className={cn(iconCls, "fill-amber-400 text-amber-400")} />
              </span>
            )}
          </span>
        );

        if (!interactive) {
          return (
            <span key={star} className="inline-flex">
              {starVisual}
            </span>
          );
        }

        return (
          <button
            key={star}
            type="button"
            onMouseMove={(e) => setHoverVal(computeHalfValue(star, e))}
            onClick={(e) => onChange?.(computeHalfValue(star, e))}
            className="inline-flex p-0.5 transition-transform hover:scale-110 focus:outline-none cursor-pointer"
            aria-label={`Rate ${star} stars`}
          >
            {starVisual}
          </button>
        );
      })}

      {showValue && (
        <span className="ml-1.5 text-xs font-semibold tabular-nums text-[var(--text)]">
          {displayed > 0 ? displayed.toFixed(1) : "—"}
        </span>
      )}
    </div>
  );
}
