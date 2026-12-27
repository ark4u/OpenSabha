"use client";

// A client component only so the link follows client-side navigation; it is rendered
// on the server too, so it works without JavaScript. It must not import @/lib/messages,
// which would send every message to every page's browser.
import { usePathname } from "next/navigation";
import { reportErrorHref } from "@/lib/report-error";

type Props = { siteUrl: string; label: string; issueTitle: string; issueBody: string };

export function ReportErrorLink({ siteUrl, label, issueTitle, issueBody }: Props) {
  const href = reportErrorHref(siteUrl, usePathname(), issueTitle, issueBody);
  return <a href={href}>{label}</a>;
}
