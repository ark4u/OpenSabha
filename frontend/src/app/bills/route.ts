// Bills: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders every Bill introduced in the 18th Lok Sabha and every Rajya Sabha Bill it has
// taken up, newest first, Government Bills before Private Member's Bills.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { type BillBrief, type Source, getBills } from "@/lib/api";
import { billNumber, billStatus } from "@/lib/bills";
import { formatIstTime, formatShortDate } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
// content-visibility skips layout/paint for offscreen rows (mobile median height 118px).
const inlineCss =
  minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8")) +
  ".bills>li{content-visibility:auto;contain-intrinsic-block-size:auto 118px}";

function renderBillList(title: string, bills: BillBrief[]): string {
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

function renderSources(sources: Source[]): string {
  return sources
    .map((source) => {
      const href = escHtml(safeHref(source.url));
      const linkText = escHtml(format(m.source.link, { credit: source.credit }));
      const fetchedText = escHtml(
        format(m.source.billsFetchedAt, { time: formatIstTime(source.fetched_at) }),
      );
      return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
    })
    .join("");
}

function renderBillsDocument(bills: BillBrief[], sources: Source[], siteUrl: string): string {
  const government = bills.filter((bill) => bill.kind === "government");
  const privateMembers = bills.filter((bill) => bill.kind === "private_member");
  const bodyContent =
    sources.length > 0
      ? renderBillList(m.bills.government, government) +
        renderBillList(m.bills.privateMembers, privateMembers) +
        renderSources(sources)
      : `<p class="sub">${escHtml(m.bills.notLoaded)}</p>`;

  const reportHref = escHtml(
    reportErrorHref(siteUrl, "/bills", m.footer.issueTitle, m.footer.issueBody),
  );
  const title = `${escHtml(m.bills.title)} · ${escHtml(m.site.name)}`;

  return (
    `<!DOCTYPE html><html lang="en"><head>` +
    `<meta charset="utf-8">` +
    `<meta name="viewport" content="width=device-width, initial-scale=1">` +
    `<title>${title}</title>` +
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
    `<main>` +
    `<h1 class="title">${escHtml(m.bills.title)}</h1>` +
    `<p class="sub">${escHtml(m.bills.intro)}</p>` +
    bodyContent +
    `</main>` +
    `<footer class="site-footer">` +
    `<p>${escHtml(m.footer.credit)}</p>` +
    `<p><a href="${reportHref}">${escHtml(m.footer.reportError)}</a></p>` +
    `</footer>` +
    `</body></html>`
  );
}

export async function GET(request: Request): Promise<Response> {
  const { bills, sources } = await getBills();
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const html = renderBillsDocument(bills, sources, siteUrl);
  const body = Buffer.from(html, "utf8");
  const etag = `"${createHash("sha256").update(body).digest("hex").slice(0, 32)}"`;

  const headers = new Headers({
    "Content-Type": "text/html; charset=utf-8",
    ETag: etag,
    "Cache-Control": "public, max-age=60, s-maxage=300, stale-while-revalidate=3600",
    "X-Content-Type-Options": "nosniff",
  });

  if (etagMatches(request.headers.get("if-none-match"), etag)) {
    return new Response(null, { status: 304, headers });
  }

  return new Response(body, { status: 200, headers });
}
