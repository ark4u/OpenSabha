// Shared URL builder for "Report an error". Kept free of @/lib/messages so the
// client component (ReportErrorLink.tsx) never pulls every message into browser bundles.
const NEW_ISSUE = "https://github.com/ark4u/DOGE/issues/new";

export function reportErrorHref(
  siteUrl: string,
  pathname: string,
  issueTitle: string,
  issueBody: string,
): string {
  const pageUrl = new URL(pathname, siteUrl).toString();
  const withUrl = (template: string) => template.replaceAll("{url}", () => pageUrl);
  const href = new URL(NEW_ISSUE);
  href.searchParams.set("title", withUrl(issueTitle));
  href.searchParams.set("body", withUrl(issueBody));
  return href.toString();
}
