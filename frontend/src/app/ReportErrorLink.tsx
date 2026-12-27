"use client";

// A client component only so the link follows client-side navigation; it is rendered
// on the server too, so it works without JavaScript. It must not import @/lib/messages,
// which would send every message to every page's browser.
import { usePathname } from "next/navigation";

const NEW_ISSUE = "https://github.com/ark4u/DOGE/issues/new";

type Props = { siteUrl: string; label: string; issueTitle: string; issueBody: string };

export function ReportErrorLink({ siteUrl, label, issueTitle, issueBody }: Props) {
  const pageUrl = new URL(usePathname(), siteUrl).toString();
  const withUrl = (template: string) => template.replaceAll("{url}", () => pageUrl);
  const href = new URL(NEW_ISSUE);
  href.searchParams.set("title", withUrl(issueTitle));
  href.searchParams.set("body", withUrl(issueBody));
  return <a href={href.toString()}>{label}</a>;
}
