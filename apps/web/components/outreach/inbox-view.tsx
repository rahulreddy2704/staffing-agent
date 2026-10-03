"use client";

import { MessagesSquare } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { EmptyState } from "@/components/empty-state";
import { Conversation } from "@/components/outreach/conversation";
import { SimulateSms } from "@/components/outreach/simulate-sms";
import { ThreadListPanel } from "@/components/outreach/thread-list";
import { usePolled } from "@/components/outreach/use-polled";
import { api } from "@/lib/api";
import { REFRESH_MS, inboxHref, parseInboxParams, threadListPath, type InboxParams, type ThreadDetail, type ThreadList } from "@/lib/outreach";
import { cn } from "@/lib/utils";

/**
 * The Inbox: conversations on the left, the open one on the right (one at a time on a phone).
 * The URL holds the view, channel, page and open thread; both sides refresh every 10 seconds
 * while the tab is visible, so replies show up within a minute.
 */
export function InboxView({ devSms }: { devSms: boolean }) {
  const search = useSearchParams();
  const params = parseInboxParams((key) => search.get(key));
  const list = usePolled<ThreadList>(threadListPath(params), REFRESH_MS);
  const threadPath = params.thread ? `/inbox/threads/${encodeURIComponent(params.thread)}` : null;
  const conversation = usePolled<ThreadDetail>(threadPath, REFRESH_MS);
  const { reload: reloadList } = list;
  const { reload: reloadConversation } = conversation;

  // Synced with useSearchParams by Next.js, without a server round trip.
  function go(next: Partial<InboxParams>, mode: "push" | "replace" = "replace") {
    const href = inboxHref({ ...params, ...next });
    if (mode === "push") window.history.pushState(null, "", href);
    else window.history.replaceState(null, "", href);
  }

  // Opening a conversation reads it, and so does a new reply arriving while it's open.
  const loaded = conversation.data !== null;
  const unread = (conversation.data?.thread.unread_count ?? 0) > 0;
  useEffect(() => {
    if (!params.thread || (loaded && !unread)) return;
    // The list reload is harmless after switching threads; it clears the unread badge.
    api<void>(`/inbox/threads/${encodeURIComponent(params.thread)}/read`, { method: "POST" })
      .then(() => void reloadList())
      .catch(() => undefined); // tried again when the conversation next has unread messages
  }, [params.thread, loaded, unread, reloadList]);

  async function changed() {
    await Promise.all([reloadConversation(), reloadList()]);
  }

  return (
    <div className="grid items-start gap-6 lg:grid-cols-5">
      <section aria-label="Conversation list" className={cn("space-y-4 lg:col-span-2", params.thread && "hidden lg:block")}>
        <ThreadListPanel
          data={list.data}
          error={list.error}
          params={params}
          onChange={(next) => go(next)}
          onOpen={(threadId) => go({ thread: threadId }, "push")}
          onRetry={() => void reloadList()}
        />
        {devSms ? <SimulateSms onReceived={() => void reloadList()} /> : null}
      </section>
      <section aria-labelledby={conversation.data ? "conversation-title" : undefined} aria-label={conversation.data ? undefined : "Open conversation"} className={cn("lg:col-span-3", !params.thread && "hidden lg:block")}>
        {params.thread ? (
          <Conversation detail={conversation.data} error={conversation.error} onBack={() => go({ thread: null }, "push")} onRetry={() => void reloadConversation()} onChanged={changed} />
        ) : (
          <EmptyState icon={MessagesSquare} title="Pick a conversation" description="Choose one on the left to read it and reply." />
        )}
      </section>
    </div>
  );
}
