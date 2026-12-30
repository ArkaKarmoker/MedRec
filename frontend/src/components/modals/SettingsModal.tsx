"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Copy,
  Cpu,
  Database,
  Download,
  ExternalLink,
  Loader2,
  LogOut,
  Monitor,
  Moon,
  Pencil,
  Settings,
  Shield,
  Star,
  Sun,
  Trash2,
  User as UserIcon,
} from "lucide-react";
import { authApi, chatApi, reviewsApi, sessionsApi } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useToast } from "@/lib/toast-context";
import type {
  LanguagePref,
  LLMProviderItem,
  ShareLinkItem,
  ThemePref,
  UserReviewItem,
} from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { HalfStarRating } from "@/components/medicines/HalfStarRating";
import { ReviewDialog } from "@/components/medicines/ReviewDialog";
import { cn } from "@/lib/utils";

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
  onAllSessionsDeleted: () => void;
}

type TabKey = "general" | "profile" | "reviews" | "security" | "data" | "providers";

export function SettingsModal({ open, onClose, onAllSessionsDeleted }: SettingsModalProps) {
  const { user, theme, language, setTheme, setLanguage, logoutAll, refreshUser } = useAuth();
  const { showToast } = useToast();

  const [tab, setTab] = useState<TabKey>("general");
  const [sharedLinks, setSharedLinks] = useState<ShareLinkItem[]>([]);
  const [loadingLinks, setLoadingLinks] = useState(false);
  const [providers, setProviders] = useState<LLMProviderItem[]>([]);

  // Profile edit
  const [firstName, setFirstName] = useState(user?.first_name || "");
  const [lastName, setLastName] = useState(user?.last_name || "");
  const [savingProfile, setSavingProfile] = useState(false);

  // My Reviews
  const [myReviews, setMyReviews] = useState<UserReviewItem[]>([]);
  const [loadingReviews, setLoadingReviews] = useState(false);
  const [editingReview, setEditingReview] = useState<UserReviewItem | null>(null);

  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [savingPw, setSavingPw] = useState(false);

  const [confirmDeleteAll, setConfirmDeleteAll] = useState(false);
  const [confirmDeleteAccount, setConfirmDeleteAccount] = useState(false);

  useEffect(() => {
    if (user) {
      setFirstName(user.first_name || "");
      setLastName(user.last_name || "");
    }
  }, [user]);

  const loadMyReviews = async () => {
    setLoadingReviews(true);
    try {
      const list = await reviewsApi.myReviews();
      setMyReviews(list);
    } catch {
      // ignore
    } finally {
      setLoadingReviews(false);
    }
  };

  useEffect(() => {
    if (!open) return;
    if (tab === "reviews") {
      loadMyReviews();
    }
    if (tab === "data") {
      setLoadingLinks(true);
      sessionsApi
        .listSharedLinks()
        .then(setSharedLinks)
        .catch(() => {})
        .finally(() => setLoadingLinks(false));
    }
    if (tab === "providers") {
      chatApi
        .providers()
        .then(setProviders)
        .catch(() => {});
    }
  }, [open, tab]);

  if (!user) return null;

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPw.length < 8) {
      showToast("New password must be at least 8 characters.", "error");
      return;
    }
    if (newPw !== confirmPw) {
      showToast("New passwords do not match.", "error");
      return;
    }
    setSavingPw(true);
    try {
      await authApi.changePassword(curPw, newPw);
      setCurPw("");
      setNewPw("");
      setConfirmPw("");
      showToast("Password updated successfully!");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to update password.", "error");
    } finally {
      setSavingPw(false);
    }
  };

  const handleExport = async () => {
    try {
      const data = await sessionsApi.exportData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `medrec-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      showToast("Chat history exported as JSON!");
    } catch {
      showToast("Failed to export data.", "error");
    }
  };

  const handleRevokeLink = async (sessionId: string) => {
    try {
      await sessionsApi.revokeShare(sessionId);
      setSharedLinks((prev) => prev.filter((l) => l.session_id !== sessionId));
      showToast("Share link revoked.");
    } catch {
      showToast("Failed to revoke link.", "error");
    }
  };

  const handleDeleteAllChats = async () => {
    try {
      await sessionsApi.deleteAll();
      setConfirmDeleteAll(false);
      onAllSessionsDeleted();
      showToast("All chat sessions deleted.");
      onClose();
    } catch {
      showToast("Failed to delete chats.", "error");
    }
  };

  const handleDeleteAccount = async () => {
    try {
      await authApi.deleteAccount();
      showToast("Account permanently deleted.");
      window.location.href = "/login";
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to delete account.", "error");
    }
  };

  const handleToggleProvider = async (p: LLMProviderItem) => {
    try {
      const updated = await chatApi.updateProvider(p.id, { is_active: !p.is_active });
      setProviders((prev) => prev.map((item) => (item.id === p.id ? updated : item)));
      showToast(`${p.name} ${updated.is_active ? "enabled" : "disabled"}.`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Admin permission required.", "error");
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      await authApi.updatePreferences({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
      });
      await refreshUser();
      showToast("Profile updated!");
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Failed to update profile.", "error");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleDeleteReview = async (reviewId: number) => {
    try {
      await reviewsApi.remove(reviewId);
      setMyReviews((prev) => prev.filter((r) => r.id !== reviewId));
      showToast("Review deleted.");
    } catch {
      showToast("Failed to delete review.", "error");
    }
  };

  const navItems: Array<{
    key: TabKey;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
  }> = [
    { key: "general", label: "General", icon: Settings },
    { key: "profile", label: "Profile", icon: UserIcon },
    { key: "reviews", label: "My Reviews", icon: Star },
    { key: "security", label: "Security", icon: Shield },
    { key: "data", label: "Data & Links", icon: Database },
    { key: "providers", label: "AI Providers", icon: Cpu },
  ];

  return (
    <Dialog open={open} onOpenChange={(isOpen) => !isOpen && onClose()}>
      <DialogContent className="flex h-[84dvh] sm:h-[540px] sm:max-h-[90vh] sm:max-w-2xl flex-col overflow-hidden p-0 pt-2.5 sm:pt-0 sm:p-0">
        <div className="flex items-center justify-between border-b border-[var(--border)] px-5 pb-3 pt-1 sm:py-3.5">
          <DialogTitle>Settings</DialogTitle>
        </div>

        <div className="flex flex-1 min-h-0 flex-col sm:flex-row">
          {/* Navigation Rail */}
          <div className="flex sm:w-44 shrink-0 sm:flex-col gap-1 overflow-x-auto border-b sm:border-b-0 sm:border-r border-[var(--border)] bg-[var(--surface-2)]/50 p-2.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => setTab(item.key)}
                  className={cn(
                    "flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors cursor-pointer",
                    tab === item.key
                      ? "bg-[var(--surface)] text-[var(--text)] shadow-2xs"
                      : "text-[var(--text-muted)] hover:text-[var(--text)]"
                  )}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {item.label}
                </button>
              );
            })}
          </div>

          {/* Content Pane */}
          <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
            {tab === "general" && (
              <>
                <div>
                  <label className="font-semibold text-[var(--text)] block mb-2.5">
                    Appearance
                  </label>
                  <div className="grid grid-cols-3 gap-2.5">
                    {(
                      [
                        { id: "light", label: "Light", icon: Sun },
                        { id: "dark", label: "Dark", icon: Moon },
                        { id: "system", label: "System", icon: Monitor },
                      ] as Array<{
                        id: ThemePref;
                        label: string;
                        icon: React.ComponentType<{ className?: string }>;
                      }>
                    ).map((opt) => {
                      const Icon = opt.icon;
                      return (
                        <button
                          key={opt.id}
                          type="button"
                          onClick={async () => {
                            await setTheme(opt.id, true);
                            showToast(`Theme set to ${opt.label}`);
                          }}
                          className={cn(
                            "flex flex-col items-center gap-1.5 rounded-xl border p-3 transition-colors cursor-pointer",
                            theme === opt.id
                              ? "border-[var(--border-strong)] bg-[var(--surface-2)] text-[var(--text)]"
                              : "border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--border-strong)] hover:text-[var(--text)]"
                          )}
                        >
                          <Icon className="h-4 w-4" />
                          <span className="font-medium">{opt.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="flex items-center justify-between border-t border-[var(--border)] pt-4">
                  <div>
                    <p className="font-semibold text-[var(--text)]">Response Language</p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Auto-detects English, বাংলা, or Banglish
                    </p>
                  </div>
                  <Select
                    value={language}
                    onValueChange={async (val) => {
                      await setLanguage(val as LanguagePref, true);
                      showToast("Language preference saved!");
                    }}
                  >
                    <SelectTrigger aria-label="Response language" className="w-[155px]">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="auto">Auto Detect</SelectItem>
                      <SelectItem value="en">English</SelectItem>
                      <SelectItem value="bn">বাংলা (Bangla)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </>
            )}

            {tab === "profile" && (
              <div className="space-y-4">
                {user.email === "demo@medrecapp.com" && (
                  <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/70 p-3 text-[11px] text-[var(--text-muted)]">
                    You are using the <strong className="text-[var(--text)]">Demo Sandbox</strong>.
                    Profile editing, public sharing, and review posting are disabled, and demo data
                    resets automatically every 6 hours.
                  </div>
                )}
                <form onSubmit={handleSaveProfile} className="space-y-3">
                  <p className="font-semibold text-[var(--text)]">Personal Details</p>
                  <div className="grid grid-cols-2 gap-2.5">
                    <div>
                      <label className="mb-1 block text-[11px] text-[var(--text-muted)]">
                        First name
                      </label>
                      <Input
                        value={firstName}
                        disabled={user.email === "demo@medrecapp.com"}
                        onChange={(e) => setFirstName(e.target.value)}
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-[var(--text-muted)]">
                        Last name
                      </label>
                      <Input
                        value={lastName}
                        disabled={user.email === "demo@medrecapp.com"}
                        onChange={(e) => setLastName(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] text-[var(--text-muted)]">{user.email}</span>
                    <Button
                      type="submit"
                      size="sm"
                      disabled={savingProfile || user.email === "demo@medrecapp.com"}
                    >
                      {savingProfile && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      Save Profile
                    </Button>
                  </div>
                </form>
                <div className="flex items-center justify-between border-t border-[var(--border)] pt-3">
                  <div>
                    <p className="font-medium text-[var(--text)]">Log out of all devices</p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Revokes all active JWT sessions immediately
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={async () => {
                      await logoutAll();
                      window.location.href = "/login";
                    }}
                  >
                    <LogOut className="h-3.5 w-3.5" /> Log out all
                  </Button>
                </div>
                <div className="flex items-center justify-between border-t border-[var(--border)] pt-3">
                  <div>
                    <p className="font-medium text-red-500">Delete account</p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Permanently deletes your account and all chats
                    </p>
                  </div>
                  {!confirmDeleteAccount ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setConfirmDeleteAccount(true)}
                      className="border-red-500/40 text-red-500 hover:bg-red-500/10"
                    >
                      Delete
                    </Button>
                  ) : (
                    <div className="flex gap-1.5">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setConfirmDeleteAccount(false)}
                      >
                        Cancel
                      </Button>
                      <Button variant="destructive" size="sm" onClick={handleDeleteAccount}>
                        Confirm
                      </Button>
                    </div>
                  )}
                </div>
              </div>
            )}

            {tab === "reviews" && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="font-semibold text-[var(--text)]">My Medicine Reviews</p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Manage all community ratings you&apos;ve posted on MedRec
                    </p>
                  </div>
                  <Link
                    href="/medicines"
                    onClick={onClose}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent-text)] hover:underline"
                  >
                    Browse Directory <ExternalLink className="h-3 w-3" />
                  </Link>
                </div>

                {loadingReviews ? (
                  <div className="flex justify-center py-8">
                    <Loader2 className="h-5 w-5 animate-spin text-[var(--text-muted)]" />
                  </div>
                ) : myReviews.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[var(--border)] py-8 text-center text-[11px] text-[var(--text-muted)]">
                    You haven&apos;t reviewed any medicines yet. Visit the Medicine Directory to
                    share your experience!
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {myReviews.map((rev) => (
                      <div
                        key={rev.id}
                        className="rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/40 p-3 space-y-1.5"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <Link
                              href={`/medicines/${rev.brand_id}`}
                              onClick={onClose}
                              className="font-semibold text-[var(--text)] hover:text-[var(--accent-text)]"
                            >
                              {rev.brand_name} {rev.brand_strength}
                            </Link>
                            <p className="text-[11px] text-[var(--text-muted)] truncate">
                              {rev.generic_name} · {rev.manufacturer_name}
                            </p>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              onClick={() => setEditingReview(rev)}
                              className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--surface)] hover:text-[var(--text)] cursor-pointer"
                              aria-label="Edit review"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteReview(rev.id)}
                              className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-red-500/10 hover:text-red-500 cursor-pointer"
                              aria-label="Delete review"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                        <HalfStarRating value={rev.rating} size="sm" showValue />
                        <p className="text-xs text-[var(--text)] leading-relaxed whitespace-pre-line">
                          {rev.comment}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {tab === "security" && (
              <form onSubmit={handleChangePassword} className="space-y-3">
                <p className="font-semibold text-[var(--text)]">Change Password</p>
                {user.has_password && (
                  <Input
                    type="password"
                    required
                    value={curPw}
                    onChange={(e) => setCurPw(e.target.value)}
                    placeholder="Current password"
                  />
                )}
                <Input
                  type="password"
                  required
                  value={newPw}
                  onChange={(e) => setNewPw(e.target.value)}
                  placeholder="New password (min 8 chars)"
                />
                <Input
                  type="password"
                  required
                  value={confirmPw}
                  onChange={(e) => setConfirmPw(e.target.value)}
                  placeholder="Confirm new password"
                />
                <Button type="submit" disabled={savingPw}>
                  {savingPw && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Update Password
                </Button>
              </form>
            )}

            {tab === "data" && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="font-semibold text-[var(--text)]">Improve MedRec AI</p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Allow anonymized feedback to improve retrieval accuracy
                    </p>
                  </div>
                  <Switch
                    checked={user.improve_model_opt_in}
                    aria-label="Improve MedRec AI"
                    onCheckedChange={async (checked) => {
                      await authApi.updatePreferences({
                        improve_model_opt_in: checked,
                      });
                      await refreshUser();
                      showToast("Preference saved.");
                    }}
                  />
                </div>

                <div className="flex items-center justify-between border-t border-[var(--border)] pt-3">
                  <div>
                    <p className="font-semibold text-[var(--text)]">Export chat history</p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Download all your conversations as structured JSON
                    </p>
                  </div>
                  <Button variant="outline" size="sm" onClick={handleExport}>
                    <Download className="h-3.5 w-3.5" /> Export JSON
                  </Button>
                </div>

                <div className="border-t border-[var(--border)] pt-3">
                  <p className="font-semibold text-[var(--text)] mb-2">Shared Links</p>
                  {loadingLinks ? (
                    <Loader2 className="h-4 w-4 animate-spin text-teal-500" />
                  ) : sharedLinks.length === 0 ? (
                    <p className="text-[11px] text-[var(--text-muted)]">No active shared links.</p>
                  ) : (
                    <div className="space-y-2">
                      {sharedLinks.map((link) => (
                        <div
                          key={link.share_id}
                          className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] px-3 py-2"
                        >
                          <span className="truncate font-medium text-[var(--text)]">
                            {link.title}
                          </span>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <button
                              type="button"
                              onClick={async () => {
                                await navigator.clipboard.writeText(link.share_url);
                                showToast("Link copied!");
                              }}
                              className="p-1 text-[var(--text-muted)] hover:text-teal-500 cursor-pointer"
                              aria-label="Copy link"
                            >
                              <Copy className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleRevokeLink(link.session_id)}
                              className="p-1 text-[var(--text-muted)] hover:text-red-500 cursor-pointer"
                              aria-label="Revoke link"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex items-center justify-between border-t border-[var(--border)] pt-3">
                  <p className="font-semibold text-red-500">Delete all chats</p>
                  {!confirmDeleteAll ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setConfirmDeleteAll(true)}
                      className="border-red-500/40 text-red-500 hover:bg-red-500/10"
                    >
                      Delete all
                    </Button>
                  ) : (
                    <div className="flex gap-1.5">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setConfirmDeleteAll(false)}
                      >
                        Cancel
                      </Button>
                      <Button variant="destructive" size="sm" onClick={handleDeleteAllChats}>
                        Confirm
                      </Button>
                    </div>
                  )}
                </div>
              </div>
            )}

            {tab === "providers" && (
              <div className="space-y-3">
                <p className="font-semibold text-[var(--text)]">
                  Multi-LLM Failover Pipeline {!user.is_admin && "(Read-only)"}
                </p>
                <p className="text-[11px] text-[var(--text-muted)]">
                  Providers are tried automatically in priority order when Auto mode is active.
                </p>
                {providers.map((p) => (
                  <div
                    key={p.id}
                    className="flex items-center justify-between rounded-xl border border-[var(--border)] p-3"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-[var(--text)]">{p.name}</span>
                        <Badge variant="secondary" className="text-[10px]">
                          Priority #{p.priority}
                        </Badge>
                        <Badge
                          variant={p.has_api_key ? "success" : "destructive"}
                          className="text-[10px]"
                        >
                          {p.has_api_key ? "Key Ready" : "No Key"}
                        </Badge>
                      </div>
                      <p className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                        Default: {p.default_model}
                      </p>
                    </div>
                    <Button
                      variant={p.is_active ? "default" : "secondary"}
                      size="sm"
                      disabled={!user.is_admin}
                      onClick={() => handleToggleProvider(p)}
                      className="rounded-full"
                    >
                      {p.is_active ? "Active" : "Disabled"}
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </DialogContent>
      {editingReview && (
        <ReviewDialog
          open={Boolean(editingReview)}
          onClose={() => setEditingReview(null)}
          brandId={editingReview.brand_id}
          brandLabel={`${editingReview.brand_name} ${editingReview.brand_strength}`.trim()}
          genericName={editingReview.generic_name}
          existingReview={{
            id: editingReview.id,
            rating: editingReview.rating,
            comment: editingReview.comment,
          }}
          onSaved={() => loadMyReviews()}
        />
      )}
    </Dialog>
  );
}
