"use client";

import { useState } from "react";

import { InviteForm } from "@/components/team/invite-form";
import { PendingInvitesCard } from "@/components/team/pending-invites-card";
import { ApiError, api } from "@/lib/api";
import type { Invite, InviteCreated, ListResponse } from "@/lib/types";

function isOpen(invite: Invite): boolean {
  return invite.status === "pending" || invite.status === "expired";
}

function sameEmail(a: string, b: string): boolean {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}

/** Owner/admin invite management. Holds the invite list so new invites and revokes show up at once. */
export function TeamInvites({ initialInvites }: { initialInvites: Invite[] }) {
  const [invites, setInvites] = useState<Invite[]>(initialInvites);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function handleInvited(created: InviteCreated) {
    setNotice(null);
    setError(null);
    // A re-invite rotates the link (resent: true): replace the older row for that email.
    setInvites((current) => [
      created,
      ...current.filter((item) => item.id !== created.id && !(isOpen(item) && sameEmail(item.email, created.email))),
    ]);
  }

  async function reload() {
    try {
      const data = await api<ListResponse<Invite>>("/invites");
      setInvites(data.items);
    } catch {
      // Keep the current list; the error message is already shown.
    }
  }

  async function handleRevoke(invite: Invite) {
    setRevokingId(invite.id);
    setNotice(null);
    setError(null);
    try {
      const updated = await api<Invite>(`/invites/${encodeURIComponent(invite.id)}/revoke`, { method: "POST" });
      setInvites((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setNotice(`Invite for ${invite.email} revoked.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We couldn't revoke that invite. Please try again.");
      // 404 (gone) or 409 (already accepted): our list is stale, so refresh it.
      if (err instanceof ApiError && (err.status === 404 || err.status === 409)) await reload();
    } finally {
      setRevokingId(null);
    }
  }

  return (
    <>
      <InviteForm onInvited={handleInvited} />
      <PendingInvitesCard
        invites={invites}
        revokingId={revokingId}
        notice={notice}
        error={error}
        onRevoke={handleRevoke}
      />
    </>
  );
}
