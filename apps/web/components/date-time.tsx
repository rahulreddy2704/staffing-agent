"use client";

import { useSyncExternalStore } from "react";

import { formatDateTime } from "@/lib/format";

const subscribe = () => () => {};

/**
 * A date and time in the viewer's timezone. The server can't know it, so it (and hydration)
 * prints UTC and the browser switches to local time right after, without a hydration mismatch.
 */
export function DateTime({ value }: { value: string }) {
  const text = useSyncExternalStore(
    subscribe,
    () => formatDateTime(value),
    () => formatDateTime(value, true),
  );
  return <time dateTime={value}>{text}</time>;
}
