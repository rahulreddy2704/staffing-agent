import { formatDateTime, formatRelativeTime } from "@/lib/format";

interface RelativeTimeProps {
  value: string;
  now?: number;
  className?: string;
}

/**
 * "5 minutes ago" with the exact timestamp on hover. Server and client clocks differ,
 * so hydration mismatches on this element are expected and suppressed.
 */
export function RelativeTime({ value, now, className }: RelativeTimeProps) {
  return (
    <time dateTime={value} title={formatDateTime(value)} className={className} suppressHydrationWarning>
      {formatRelativeTime(value, now)}
    </time>
  );
}
