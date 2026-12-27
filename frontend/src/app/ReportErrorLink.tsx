"use client";

// A client component so the link follows client-side navigation; it is rendered on the
// server too, so it works without JavaScript. It must not import @/lib/messages, which
// would send every message to every page's browser.
import { usePathname } from "next/navigation";
import { useSyncExternalStore } from "react";

const NEW_ISSUE = "https://github.com/ark4u/DOGE/issues/new";

type Props = { label: string; issueTitle: string; issueBody: string };

const neverChanges = () => () => {};
const browserOrigin = () => window.location.origin;

/** SITE_URL on the server; unknown while the browser hydrates. Reading it here, and not in the
    layout behind connection(), leaves the "Not found" page static: a page rendered on request
    still has the SITE_URL of the running server, and one rendered by the build has none. */
function serverOrigin(): string | undefined {
  if (typeof window !== "undefined" || process.env.NEXT_PHASE === "phase-production-build") return undefined;
  return process.env.SITE_URL;
}

export function ReportErrorLink({ label, issueTitle, issueBody }: Props) {
  const pathname = usePathname();
  const origin = useSyncExternalStore(neverChanges, browserOrigin, serverOrigin);
  const href = new URL(NEW_ISSUE);
  // Without the page's address, the link still opens a new, empty issue.
  if (origin) {
    const pageUrl = new URL(pathname, origin).toString();
    const withUrl = (template: string) => template.replaceAll("{url}", () => pageUrl);
    href.searchParams.set("title", withUrl(issueTitle));
    href.searchParams.set("body", withUrl(issueBody));
  }
  // The server's href has the page's address and the hydrating one does not; the browser's
  // own origin replaces both straight after.
  return (
    <a href={href.toString()} suppressHydrationWarning>
      {label}
    </a>
  );
}
