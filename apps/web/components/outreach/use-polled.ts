"use client";

import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react";

import { ApiError, api } from "@/lib/api";
import type { MessageTemplate } from "@/lib/outreach";

function message(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Please try again.";
}

/** Calls `tick` every `ms` while the page is visible, and right away when it's shown again. */
export function useVisibleInterval(tick: () => void, ms: number, enabled = true): void {
  const onTick = useEffectEvent(tick);
  useEffect(() => {
    if (!enabled) return;
    let timer: number | undefined;
    const start = () => {
      window.clearInterval(timer);
      timer = window.setInterval(() => onTick(), ms);
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        onTick();
        start();
      } else {
        window.clearInterval(timer);
      }
    };
    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [ms, enabled]);
}

interface Loaded<T> {
  path: string;
  data: T | null;
  error: string | null;
}

export interface Polled<T> {
  data: T | null;
  /** Only when nothing could be loaded; a failed refresh keeps the data already shown. */
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
}

/**
 * GETs `path`, then again every `ms` while the page is visible (`ms` null: once). A null path
 * loads nothing. A response for a path the caller has moved on from is dropped, and so is one
 * that a later request (a poll, or a reload after a change) already overtook.
 */
export function usePolled<T>(path: string | null, ms: number | null): Polled<T> {
  const [state, setState] = useState<Loaded<T> | null>(null);
  const wanted = useRef(path);
  const latest = useRef(0);

  const load = useCallback((target: string) => {
    const request = ++latest.current;
    const stale = () => wanted.current !== target || latest.current !== request;
    return api<T>(target).then(
      (data) => {
        if (!stale()) setState({ path: target, data, error: null });
      },
      (err: unknown) => {
        if (stale()) return;
        setState((prev) => (prev?.path === target && prev.data !== null ? prev : { path: target, data: null, error: message(err) }));
      },
    );
  }, []);

  useEffect(() => {
    wanted.current = path;
    if (path !== null) void load(path);
  }, [path, load]);

  useVisibleInterval(
    () => {
      if (path !== null) void load(path);
    },
    ms ?? 0,
    path !== null && ms !== null,
  );

  const reload = useCallback(() => (path === null ? Promise.resolve() : load(path)), [path, load]);
  const current = state !== null && state.path === path ? state : null;
  return { data: current?.data ?? null, error: current?.error ?? null, loading: path !== null && current === null, reload };
}

/** Every live template, both channels (built-in ones included when a channel has no default). */
export function useTemplates(): Polled<MessageTemplate[]> {
  return usePolled<MessageTemplate[]>("/outreach/templates", null);
}
