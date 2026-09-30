/**
 * The small StaffPilot panel on a job site, in a Shadow DOM so the site's CSS can't change it
 * (and it can't change the site). API data is only ever set as textContent.
 */

const STYLE = `
:host { all: initial; }
.panel { position: fixed; right: 16px; bottom: 16px; z-index: 2147483647; width: 300px; max-height: 70vh; overflow: auto;
  font: 13px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; color: #111827; background: #fff;
  border: 1px solid #d1d5db; border-radius: 10px; box-shadow: 0 8px 24px rgba(0,0,0,.18); }
.head { display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; border-bottom: 1px solid #e5e7eb; font-weight: 600; }
.body { padding: 10px 12px; display: grid; gap: 8px; }
button { font: inherit; border-radius: 6px; padding: 6px 10px; cursor: pointer; border: 1px solid #d1d5db; background: #fff; color: #111827; }
button.primary { background: #111827; color: #fff; border-color: #111827; }
button:disabled { opacity: .6; cursor: default; }
button.icon { border: 0; padding: 2px 6px; background: transparent; font-size: 16px; line-height: 1; }
select { font: inherit; width: 100%; padding: 5px; border-radius: 6px; border: 1px solid #d1d5db; }
.muted { color: #6b7280; }
.error { color: #b91c1c; }
.ok { color: #15803d; font-weight: 600; }
ul { margin: 0; padding-left: 18px; }
`;

export interface PanelElements {
  root: ShadowRoot;
  body: HTMLElement;
}

export function mountPanel(onClose: () => void): PanelElements {
  const host = document.createElement("staffpilot-panel");
  const root = host.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = STYLE;
  const panel = element("section", { className: "panel", role: "dialog", "aria-label": "StaffPilot" });
  const head = element("div", { className: "head" }, "StaffPilot");
  const close = element("button", { className: "icon", type: "button", "aria-label": "Hide StaffPilot" }, "×");
  close.addEventListener("click", () => {
    host.remove();
    onClose();
  });
  head.append(close);
  const body = element("div", { className: "body" });
  panel.append(head, body);
  root.append(style, panel);
  document.documentElement.append(host);
  return { root, body };
}

export function element<K extends keyof HTMLElementTagNameMap>(tag: K, attributes: Record<string, string> = {}, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "className") node.className = value;
    else node.setAttribute(name, value);
  }
  if (text !== undefined) node.textContent = text;
  return node;
}

export function button(label: string, onClick: () => void, primary = false): HTMLButtonElement {
  const node = element("button", { type: "button", className: primary ? "primary" : "" }, label);
  node.addEventListener("click", onClick);
  return node;
}

export function paragraph(text: string, className = ""): HTMLParagraphElement {
  const node = element("p", { className }, text);
  node.style.margin = "0";
  return node;
}
