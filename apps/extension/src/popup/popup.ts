/** The toolbar popup: who's connected, the prepared submissions, and connecting. */

import { ask } from "../lib/messages";
import { isAllowedPortal, portalOrigins, safeLink } from "../lib/portal";
import type { Connection } from "../lib/types";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

function setError(message: string): void {
  $("error").textContent = message;
}

async function renderPrepared(): Promise<void> {
  const list = $("prepared");
  list.replaceChildren();
  const context = await ask({ type: "context", url: "" });
  if (!context.ok) {
    setError(context.error);
    return;
  }
  if (!context.data.length) {
    const empty = document.createElement("li");
    empty.textContent = "Nothing prepared. Apply a consultant in StaffPilot first.";
    list.append(empty);
    return;
  }
  for (const item of context.data) {
    const row = document.createElement("li");
    const name = document.createElement("div");
    name.textContent = `${item.candidate.full_name} — ${item.job.title ?? "Requirement"}`;
    row.append(name);
    const link = safeLink(item.posting_url);
    if (link) {
      const open = document.createElement("a");
      open.href = link;
      open.target = "_blank";
      open.rel = "noopener noreferrer";
      open.textContent = "Open posting";
      row.append(open);
    }
    list.append(row);
  }
}

async function render(): Promise<void> {
  setError("");
  const stored = (await chrome.storage.local.get(["portalOrigin", "token", "user", "agencyName"])) as Connection;
  const portal = stored.portalOrigin ?? portalOrigins()[0] ?? "";
  $<HTMLInputElement>("portal").value = portal;
  if (!stored.token) {
    $("status").textContent = "Not connected.";
    $("connected").hidden = true;
    $("disconnected").hidden = false;
    return;
  }
  const me = await ask({ type: "me" });
  if (!me.ok) {
    $("status").textContent = me.status === 401 ? "Disconnected. Connect again." : me.error;
    $("connected").hidden = true;
    $("disconnected").hidden = false;
    return;
  }
  $("status").textContent = `Connected as ${me.data.user.name} (${me.data.agency.name}).`;
  $("connected").hidden = false;
  $("disconnected").hidden = true;
  await renderPrepared();
}

function chosenPortal(): string | null {
  const value = $<HTMLInputElement>("portal").value.trim().replace(/\/+$/, "");
  if (!isAllowedPortal(value)) {
    setError(`This extension works with ${portalOrigins().join(", ")}.`);
    return null;
  }
  return value;
}

$("connect").addEventListener("click", async () => {
  const portal = chosenPortal();
  if (!portal) return;
  await chrome.storage.local.set({ portalOrigin: portal });
  await chrome.tabs.create({ url: `${portal}/settings/extension?connect=${chrome.runtime.id}` });
});

$("use-token").addEventListener("click", async () => {
  const portal = chosenPortal();
  const token = $<HTMLInputElement>("token").value.trim();
  if (!portal || !token) return;
  const result = await ask({ type: "connect", portalOrigin: portal, token });
  if (!result.ok) setError(result.error);
  else await render();
});

$("disconnect").addEventListener("click", async () => {
  await ask({ type: "disconnect" });
  await render();
});

void render();
