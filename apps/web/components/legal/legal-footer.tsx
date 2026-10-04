import Link from "next/link";

import { businessDetails } from "@/lib/business";
import { cn } from "@/lib/utils";

const linkClass = "underline-offset-4 hover:text-foreground hover:underline";

/** Terms, privacy and the support contact, under every public and signed-in page. */
export async function LegalFooter({ className }: { className?: string }) {
  const { supportEmail, businessName } = await businessDetails();
  return (
    <footer
      className={cn(
        "flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-xs text-muted-foreground",
        className,
      )}
    >
      {businessName ? <span>{businessName}</span> : null}
      <Link href="/terms" className={linkClass}>
        Terms
      </Link>
      <Link href="/privacy" className={linkClass}>
        Privacy
      </Link>
      {supportEmail ? (
        <a href={`mailto:${supportEmail}`} className={linkClass}>
          {supportEmail}
        </a>
      ) : null}
    </footer>
  );
}
