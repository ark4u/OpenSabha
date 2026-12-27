// A Session: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders its Sitting periods, the Recesses between them, its Sittings, the Bills the
// Lok Sabha passed during it, and how many Questions were answered in it.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { type BillBrief, type Session, type Source, findSession } from "@/lib/api";
import { billNumber, billStatus } from "@/lib/bills";
import { formatIstTime, formatRange, formatShortDate, formatShortDay } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, formatWhole, getMessages, list, plural, pluralCount } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
const inlineCss = minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8"));

function renderSourceNote(source: Source, fetchedAt?: string): string {
  const href = escHtml(safeHref(source.url));
  const linkText = escHtml(format(m.source.link, { credit: source.credit }));
  const fetchedText = escHtml(
    format(fetchedAt ?? m.source.fetchedAt, { time: formatIstTime(source.fetched_at) }),
  );
  return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
}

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

function renderDocument(titleText: string, mainContent: string, pathname: string, siteUrl: string): string {
  const reportHref = escHtml(
    reportErrorHref(siteUrl, pathname, m.footer.issueTitle, m.footer.issueBody),
  );
  const title = `${escHtml(titleText)} · ${escHtml(m.site.name)}`;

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
    `<main>${mainContent}</main>` +
    `<footer class="site-footer">` +
    `<p>${escHtml(m.footer.credit)}</p>` +
    `<p><a href="${reportHref}">${escHtml(m.footer.reportError)}</a></p>` +
    `</footer>` +
    `</body></html>`
  );
}

function renderNotFoundDocument(pathname: string, siteUrl: string): string {
  const main =
    `<h1 class="title">${escHtml(m.notFound.title)}</h1>` +
    `<p class="sub">${escHtml(m.notFound.text)}</p>` +
    `<p class="back"><a href="/">${escHtml(m.notFound.home)}</a></p>`;
  return renderDocument(m.notFound.title, main, pathname, siteUrl);
}

function renderSessionDocument(session: Session, siteUrl: string): string {
  const sittings = session.sitting_periods.reduce(
    (total, period) => total + period.sittings.length,
    0,
  );
  const sessionTitle = format(m.session.name, { session: session.session });

  let periodsHtml = "";
  for (const period of session.sitting_periods) {
    const recess = session.recesses.find((r) => r.after_sitting_period === period.number);
    let daysHtml = "";
    for (const date of period.sittings) {
      const href = escHtml(`/sittings/${encodeURIComponent(date)}`);
      daysHtml += `<li><a href="${href}">${escHtml(formatShortDay(date))}</a></li>`;
    }
    for (const date of period.scheduled) {
      daysHtml +=
        `<li class="scheduled">${escHtml(formatShortDay(date))} ` +
        `<span>${escHtml(m.sessionPage.scheduled)}</span></li>`;
    }
    periodsHtml +=
      `<section class="period">` +
      `<h2>${escHtml(format(m.sessionPage.sittingPeriod, { number: period.number }))}` +
      `<span>${escHtml(formatRange(period.first_date, period.last_date))}</span></h2>` +
      `<ul class="days">${daysHtml}</ul>` +
      `</section>`;
    if (recess) {
      periodsHtml += `<p class="recess">${escHtml(
        format(m.sessionPage.recess, { range: formatRange(recess.first_date, recess.last_date) }),
      )}</p>`;
    }
  }

  const notHeldHtml =
    session.not_held.length > 0
      ? `<p class="not-held">${escHtml(
          format(m.sessionPage.notHeld, {
            // Each day kept on one line: "Wed, 2 Dec".
            days: list(session.not_held.map((date) => formatShortDay(date).replaceAll(" ", "\u00a0"))),
          }),
        )}</p>`
      : "";

  const billsHtml =
    session.bills_sources.length > 0
      ? renderBillList(
          plural(m.sessionPage.billsPassed, session.bills_passed.length),
          session.bills_passed,
        )
      : "";

  const sourcesHtml =
    (session.source ? renderSourceNote(session.source) : "") +
    (session.debates_source ? renderSourceNote(session.debates_source, m.source.debatesFetchedAt) : "") +
    session.bills_sources
      .map((source) => renderSourceNote(source, m.source.billsFetchedAt))
      .join("");

  let questionsBody: string;
  if (session.questions) {
    const q = session.questions;
    const summary =
      q.answered > 0
        ? `<p>${escHtml(
            format(m.questions.answered, {
              questions: pluralCount(m.questions.count, q.answered),
              split: format(m.questions.split, {
                starred: formatWhole(q.starred),
                unstarred: formatWhole(q.unstarred),
              }),
            }),
          )}</p>`
        : `<p class="note">${escHtml(
            session.first_date > q.data_up_to ? m.questions.sessionNotPublished : m.questions.sessionNone,
          )}</p>`;
    questionsBody =
      summary +
      `<p class="note">${escHtml(m.questions.types)}</p>` +
      `<p class="data-up-to">${escHtml(
        format(m.questions.dataUpTo, { date: formatShortDate(q.data_up_to) }),
      )}</p>` +
      renderSourceNote(q.source, m.questions.fetchedAt);
  } else {
    questionsBody = `<p class="note">${escHtml(m.questions.notLoadedYet)}</p>`;
  }

  const main =
    `<p class="back"><a href="/sessions">${escHtml(m.sessionPage.back)}</a></p>` +
    `<h1 class="title">${escHtml(sessionTitle)}</h1>` +
    `<p class="sub">${escHtml(formatRange(session.first_date, session.last_date))}</p>` +
    `<p class="sub">${escHtml(plural(m.sessions.sittings, sittings))}</p>` +
    periodsHtml +
    notHeldHtml +
    billsHtml +
    sourcesHtml +
    `<section class="figure">` +
    `<h2 class="section-title">${escHtml(m.questions.title)}</h2>` +
    questionsBody +
    `</section>`;

  const pathname = `/sessions/${encodeURIComponent(String(session.session))}`;
  return renderDocument(sessionTitle, main, pathname, siteUrl);
}

export async function GET(
  request: Request,
  context: RouteContext<"/sessions/[session]">,
): Promise<Response> {
  const { session: sessionParam } = await context.params;
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const session = await findSession(sessionParam);

  if (!session) {
    const pathname = `/sessions/${encodeURIComponent(sessionParam)}`;
    const html = renderNotFoundDocument(pathname, siteUrl);
    return new Response(html, {
      status: 404,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  }

  const html = renderSessionDocument(session, siteUrl);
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
