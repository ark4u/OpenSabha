// Shared HTML shell, source note, and response helpers for /ministries pure-HTML Route Handlers.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import type { Source } from "@/lib/api";
import { formatIstTime } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
const baseCss = minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8"));

export const CACHE_CONTROL = "public, max-age=60, s-maxage=300, stale-while-revalidate=3600";

export function renderSourceNote(source: Source, fetchedAt?: string): string {
  const href = escHtml(safeHref(source.url));
  const linkText = escHtml(format(m.source.link, { credit: source.credit }));
  const fetchedText = escHtml(
    format(fetchedAt ?? m.source.fetchedAt, { time: formatIstTime(source.fetched_at) }),
  );
  return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
}

export function renderDocument({
  title,
  main,
  reportPath,
  extraCss = "",
}: {
  title: string;
  main: string;
  reportPath: string;
  extraCss?: string;
}): string {
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const reportHref = escHtml(
    reportErrorHref(siteUrl, reportPath, m.footer.issueTitle, m.footer.issueBody),
  );
  const fullTitle = `${escHtml(title)} · ${escHtml(m.site.name)}`;

  return (
    `<!DOCTYPE html><html lang="en"><head>` +
    `<meta charset="utf-8">` +
    `<meta name="viewport" content="width=device-width, initial-scale=1">` +
    `<title>${fullTitle}</title>` +
    `<meta name="description" content="${escHtml(m.site.description)}">` +
    `<style>${baseCss}${extraCss}</style>` +
    `</head><body>` +
    `<header class="site-header">` +
    `<a class="brand" href="/">${escHtml(m.site.name)}</a>` +
    `<span class="tagline">${escHtml(m.site.tagline)}</span>` +
    `<nav>` +
    `<a href="/sessions">${escHtml(m.nav.sessions)}</a>` +
    `<a href="/bills">${escHtml(m.nav.bills)}</a>` +
    `<a href="/ministries">${escHtml(m.nav.ministries)}</a>` +
    `<a class="find" href="/members">${escHtml(m.nav.findYourMp)}</a>` +
    `</nav></header>` +
    `<main>${main}</main>` +
    `<footer class="site-footer">` +
    `<p>${escHtml(m.footer.credit)}</p>` +
    `<p><a href="${reportHref}">${escHtml(m.footer.reportError)}</a></p>` +
    `</footer>` +
    `</body></html>`
  );
}

export function htmlResponse(request: Request, html: string): Response {
  const body = Buffer.from(html, "utf8");
  const etag = `"${createHash("sha256").update(body).digest("hex").slice(0, 32)}"`;

  const headers = new Headers({
    "Content-Type": "text/html; charset=utf-8",
    ETag: etag,
    "Cache-Control": CACHE_CONTROL,
    "X-Content-Type-Options": "nosniff",
  });

  if (etagMatches(request.headers.get("if-none-match"), etag)) {
    return new Response(null, { status: 304, headers });
  }

  return new Response(body, { status: 200, headers });
}

export function notFoundResponse(reportPath: string): Response {
  const main =
    `<h1 class="title">${escHtml(m.notFound.title)}</h1>` +
    `<p class="sub">${escHtml(m.notFound.text)}</p>` +
    `<p class="back"><a href="/">${escHtml(m.notFound.home)}</a></p>`;

  const html = renderDocument({ title: m.notFound.title, main, reportPath });
  return new Response(Buffer.from(html, "utf8"), {
    status: 404,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
