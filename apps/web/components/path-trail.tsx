import Link from "next/link";
import { Fragment } from "react";

export interface Crumb {
  label: string;
  // The last crumb is the current page and has no href.
  href?: string;
}

// Shown only on record pages (requirement, job, hotlist, candidate, import), where the path says where the record sits.
export function PathTrail({ trail }: { trail: Crumb[] }) {
  return (
    <nav aria-label="Path" className="min-w-0 text-sm">
      <ol className="flex min-w-0 flex-wrap items-center gap-x-1.5 text-muted-foreground">
        {trail.map((crumb, index) => (
          <Fragment key={`${index}-${crumb.label}`}>
            {index > 0 ? (
              <li aria-hidden="true" className="shrink-0">
                /
              </li>
            ) : null}
            <li className="min-w-0 [overflow-wrap:anywhere]">
              {crumb.href ? (
                <Link href={crumb.href} className="whitespace-nowrap underline-offset-4 hover:text-foreground hover:underline">
                  {crumb.label}
                </Link>
              ) : (
                <span aria-current="page" className="text-foreground">
                  {crumb.label}
                </span>
              )}
            </li>
          </Fragment>
        ))}
      </ol>
    </nav>
  );
}
