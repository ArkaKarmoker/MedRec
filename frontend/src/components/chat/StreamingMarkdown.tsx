"use client";

import React, { memo } from "react";
import { Streamdown } from "streamdown";
import rehypeSanitize from "rehype-sanitize";
import { cn } from "@/lib/utils";

interface StreamingMarkdownProps {
  content: string;
  isStreaming?: boolean;
  className?: string;
}

const REHYPE_PLUGINS = [rehypeSanitize];

/**
 * High-performance streaming Markdown renderer powered by Vercel Streamdown.
 * - Heals incomplete tables, bold spans, lists, and code fences during live SSE streaming (zero flicker).
 * - Memoizes settled blocks so React only re-renders the active tail block at 60fps.
 * - Enforces rehype-sanitize for strict XSS protection on clinical content.
 */
export const StreamingMarkdown = memo(function StreamingMarkdown({
  content,
  isStreaming = false,
  className,
}: StreamingMarkdownProps) {
  return (
    <div className={cn("medrec-prose", className)}>
      <Streamdown
        mode={isStreaming ? "streaming" : "static"}
        isAnimating={isStreaming}
        parseIncompleteMarkdown
        caret={isStreaming ? "circle" : undefined}
        rehypePlugins={REHYPE_PLUGINS}
        linkSafety={{ enabled: false }}
        controls={{ table: true, code: true }}
      >
        {content}
      </Streamdown>
    </div>
  );
});
