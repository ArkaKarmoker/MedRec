import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  DataTablePagination,
  getPaginationRange,
} from "@/components/ui/pagination";

describe("getPaginationRange", () => {
  it("returns all pages when totalPages fits without ellipsis", () => {
    expect(getPaginationRange(1, 5)).toEqual([1, 2, 3, 4, 5]);
    expect(getPaginationRange(4, 7)).toEqual([1, 2, 3, 4, 5, 6, 7]);
  });

  it("shows right ellipsis near start and left ellipsis near end", () => {
    expect(getPaginationRange(1, 1275)).toEqual([
      1,
      2,
      3,
      4,
      5,
      "ellipsis-right",
      1275,
    ]);
    expect(getPaginationRange(1274, 1275)).toEqual([
      1,
      "ellipsis-left",
      1271,
      1272,
      1273,
      1274,
      1275,
    ]);
  });

  it("shows both ellipses in the middle of a large dataset", () => {
    expect(getPaginationRange(50, 1275)).toEqual([
      1,
      "ellipsis-left",
      49,
      50,
      51,
      "ellipsis-right",
      1275,
    ]);
  });
});

describe("DataTablePagination", () => {
  it("renders exact item range, active page, and handles click + jump-to-page", () => {
    const onPageChange = vi.fn();
    render(
      <DataTablePagination
        page={2}
        pageSize={20}
        total={25481}
        totalPages={1275}
        itemLabel="medicines"
        onPageChange={onPageChange}
      />
    );

    expect(screen.getByText(/21–40/)).toBeTruthy();
    expect(screen.getByText(/25,481/)).toBeTruthy();

    const activeBtn = screen.getByRole("button", { name: "Page 2" });
    expect(activeBtn.getAttribute("aria-current")).toBe("page");

    fireEvent.click(screen.getByRole("button", { name: "Page 5" }));
    expect(onPageChange).toHaveBeenCalledWith(5);

    fireEvent.click(screen.getByRole("button", { name: "Go to last page" }));
    expect(onPageChange).toHaveBeenCalledWith(1275);

    const jumpInput = screen.getByLabelText("Jump to page number");
    fireEvent.change(jumpInput, { target: { value: "42" } });
    fireEvent.submit(jumpInput.closest("form")!);
    expect(onPageChange).toHaveBeenCalledWith(42);
  });
});
