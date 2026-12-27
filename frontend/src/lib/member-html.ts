// Shared pure-HTML rendering helpers for /members, /members/[member], and /people/[person].
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import type { BillBrief, MinistryBrief, Office, Source } from "@/lib/api";
import { billNumber, billStatus } from "@/lib/bills";
import { formatIstTime, formatShortDate } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages } from "@/lib/messages";
import { officePeriod, officeTitle } from "@/lib/offices";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();
const conjunction = new Intl.ListFormat(m.locale, { type: "conjunction" });

const CACHE_CONTROL = "public, max-age=60, s-maxage=300, stale-while-revalidate=3600";

let cachedCss: string | null = null;

/** Reads and minifies globals.css once per server process so inline styles never drift. */
export function getInlineCss(): string {
  if (cachedCss === null) {
    cachedCss =
      minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8")) +
      ".questions>li{content-visibility:auto;contain-intrinsic-block-size:auto 68px}";
  }
  return cachedCss;
}

/** Fills {name} placeholders with already-escaped HTML fragments while escaping literal text. */
export function renderFormatted(message: string, values: Record<string, string>): string {
  return message
    .split(/\{(\w+)\}/g)
    .map((part, i) => (i % 2 === 1 && part in values ? values[part] : escHtml(part)))
    .join("");
}

export function renderSourceNote(source: Source, fetchedAt?: string): string {
  const href = escHtml(safeHref(source.url));
  const linkText = escHtml(format(m.source.link, { credit: source.credit }));
  const fetchedText = escHtml(
    format(fetchedAt ?? m.source.fetchedAt, { time: formatIstTime(source.fetched_at) }),
  );
  return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
}

export function renderPhoto(photoKey: string, name: string, photo: Source | null): string {
  if (!photo) {
    return `<figure class="photo"><div class="none">${escHtml(m.member.noPhoto)}</div></figure>`;
  }
  const src = escHtml(`/photos/${encodeURIComponent(photoKey)}`);
  const alt = escHtml(format(m.member.photoAlt, { name }));
  const creditLink = `<a href="${escHtml(safeHref(photo.url))}">${escHtml(photo.credit)}</a>`;
  const caption = renderFormatted(m.member.photoCredit, { credit: creditLink });
  return (
    `<figure class="photo">` +
    `<img src="${src}" alt="${alt}" width="76" height="94" loading="eager" decoding="async">` +
    `<figcaption>${caption}</figcaption>` +
    `</figure>`
  );
}

function renderMinistryLinks(ministries: MinistryBrief[]): string {
  let next = 0;
  return conjunction
    .formatToParts(ministries.map((ministry) => ministry.name))
    .map((part) => {
      if (part.type === "literal") return escHtml(part.value);
      const ministry = ministries[next++];
      return `<a href="${escHtml(`/ministries/${encodeURIComponent(ministry.slug)}`)}">${escHtml(ministry.name)}</a>`;
    })
    .join("");
}

export function renderOffices(offices: Office[]): string {
  const items = offices
    .map((office) => {
      const title = `<span class="lead">${escHtml(officeTitle(office))}</span>`;
      const ministries =
        office.ministries.length > 0
          ? `<span class="ministries">${renderMinistryLinks(office.ministries)}</span>`
          : "";
      const sourceHref = escHtml(safeHref(office.source.url));
      const sourceLabel = escHtml(format(m.source.link, { credit: office.source.credit }));
      return (
        `<li>${title}${ministries}` +
        `<small>${escHtml(officePeriod(office))} · <a href="${sourceHref}">${sourceLabel}</a></small>` +
        `</li>`
      );
    })
    .join("");
  return `<h2 class="section-title">${escHtml(m.office.title)}</h2><ul class="list offices">${items}</ul>`;
}

export function renderBillList(title: string, bills: BillBrief[]): string {
  const heading = `<h2 class="section-title">${escHtml(title)}</h2>`;
  if (bills.length === 0) return heading;
  let items = "";
  for (const bill of bills) {
    const href = escHtml(`/bills/${encodeURIComponent(bill.slug)}`);
    const rowTitle = escHtml(bill.title);
    const meta = `${escHtml(billNumber(bill))} · ${escHtml(m.bill.kinds[bill.kind])}`;
    const introduced = format(m.bill.introduced, { date: formatShortDate(bill.introduced_date) });
    const status = `${escHtml(introduced)} · ${escHtml(billStatus(bill))}`;
    items +=
      `<li><a href="${href}">` +
      `<span class="row-title">${rowTitle}</span>` +
      `<span class="row-sub">${meta}</span>` +
      `<span class="row-sub">${status}</span>` +
      `</a></li>`;
  }
  return `${heading}<ul class="rows bills">${items}</ul>`;
}

export function renderBillSources(sources: Source[]): string {
  return sources.map((source) => renderSourceNote(source, m.source.billsFetchedAt)).join("");
}

export function renderDocument(
  title: string,
  mainHtml: string,
  reportPath: string,
  siteUrl: string,
  inlineCss: string,
): string {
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
    `<style>${inlineCss}</style>` +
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
    `<main>${mainHtml}</main>` +
    `<footer class="site-footer">` +
    `<p>${escHtml(m.footer.credit)}</p>` +
    `<p><a href="${reportHref}">${escHtml(m.footer.reportError)}</a></p>` +
    `</footer>` +
    `</body></html>`
  );
}

export function htmlOkResponse(request: Request, html: string): Response {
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

export function htmlNotFoundResponse(reportPath: string, siteUrl: string, inlineCss: string): Response {
  const mainHtml =
    `<h1 class="title">${escHtml(m.notFound.title)}</h1>` +
    `<p class="sub">${escHtml(m.notFound.text)}</p>` +
    `<p class="back"><a href="/">${escHtml(m.notFound.home)}</a></p>`;
  const html = renderDocument(m.notFound.title, mainHtml, reportPath, siteUrl, inlineCss);
  return new Response(html, {
    status: 404,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
