import React from "react";
import { ChatShell } from "@/components/chat/ChatShell";

/**
 * Persistent App Router layout for /chat and /chat/[sessionId].
 * Keeps Sidebar, session list, model catalog, and in-memory chat cache mounted
 * across session switches so navigating between chats never flashes or reloads.
 */
export default function ChatLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <ChatShell />
      {children}
    </>
  );
}
