import type { ChatMessage } from "./types";

export interface BranchEntry {
  /** Stable fork key (parentId) used to store the user's active sibling selection */
  forkKey: string;
  /** Currently visible message on the active path */
  message: ChatMessage;
  /** All sibling versions at this point in the tree (edited user prompts or regenerated AI replies) */
  versions: ChatMessage[];
  /** Index of `message` inside `versions` */
  activeIdx: number;
}

const ROOT_KEY = "__root__";

/**
 * Resolves a flat list of session messages (supporting both ChatGPT/Claude tree branching via
 * `parent_id` + `branch_group_id` AND legacy linear messages where user `parent_id` was null)
 * into the single active conversation path, with sibling version arrays at every fork.
 */
export function resolveActiveBranch(
  messages: ChatMessage[],
  selectedByFork: Record<string, number>
): BranchEntry[] {
  if (!messages.length) return [];

  const sorted = [...messages].sort((a, b) => {
    const tDiff = new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
    if (tDiff !== 0) return tDiff;
    return (a.version_index || 1) - (b.version_index || 1);
  });

  const validIds = new Set(sorted.map((m) => m.id));
  const groupParent = new Map<string, string>();
  const childrenByParent = new Map<string, ChatMessage[]>();

  let lastAssistantId: string | null = null;
  let rootUserGroupId: string | null = null;

  for (const msg of sorted) {
    let parentKey: string;

    if (msg.parent_id && validIds.has(msg.parent_id)) {
      parentKey = msg.parent_id;
    } else if (msg.branch_group_id && groupParent.has(msg.branch_group_id)) {
      // Edited sibling inherits the exact effective parent of its original version
      parentKey = groupParent.get(msg.branch_group_id)!;
    } else if (msg.role === "user") {
      if (rootUserGroupId === null) {
        parentKey = ROOT_KEY;
        rootUserGroupId = msg.branch_group_id || msg.id;
      } else if (msg.branch_group_id && msg.branch_group_id === rootUserGroupId) {
        parentKey = ROOT_KEY;
      } else if (lastAssistantId) {
        // Legacy linear user turn (parent_id was null): bridge under the preceding assistant reply
        parentKey = lastAssistantId;
      } else {
        parentKey = ROOT_KEY;
      }
    } else {
      parentKey = ROOT_KEY;
    }

    if (msg.branch_group_id && !groupParent.has(msg.branch_group_id)) {
      groupParent.set(msg.branch_group_id, parentKey);
    }

    const list = childrenByParent.get(parentKey) || [];
    list.push(msg);
    childrenByParent.set(parentKey, list);

    if (msg.role === "assistant") {
      lastAssistantId = msg.id;
    }
  }

  // Walk downward from ROOT following the selected sibling at each fork (defaulting to latest version)
  const path: BranchEntry[] = [];
  const visited = new Set<string>();
  let currentParent = ROOT_KEY;

  while (true) {
    const siblings = childrenByParent.get(currentParent);
    if (!siblings || siblings.length === 0) break;

    const ordered = [...siblings].sort((a, b) => {
      const vDiff = (a.version_index || 1) - (b.version_index || 1);
      if (vDiff !== 0) return vDiff;
      return new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
    });

    const requested = selectedByFork[currentParent];
    const activeIdx =
      requested !== undefined
        ? Math.max(0, Math.min(requested, ordered.length - 1))
        : ordered.length - 1;

    const activeMsg = ordered[activeIdx];
    if (!activeMsg || visited.has(activeMsg.id)) break;
    visited.add(activeMsg.id);

    path.push({
      forkKey: currentParent,
      message: activeMsg,
      versions: ordered,
      activeIdx,
    });

    currentParent = activeMsg.id;
  }

  return path;
}
