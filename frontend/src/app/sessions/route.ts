// Sessions: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders every Session of the 18th Lok Sabha, newest first, with its Sitting periods.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { type SessionSummary, type Source, getSessions } from "@/lib/api";
import { formatIstTime, formatRange } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages, list, plural } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
const inlineCss = minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8"));

/** "23 Sittings", "7 Sitting days scheduled", or both while some are still to come. */
function sittingsLabel(session: SessionSummary): string {
  const sittings = plural(m.sessions.sittings, session.sittings);
  const scheduled = plural(m.sessions.scheduled, session.scheduled);
  if (session.scheduled === 0) return sittings;
  if (session.sittings === 0) return scheduled;
  return format(m.sessions.heldAndScheduled, { sittings, scheduled });
}

function renderSourceNote(source: Source, fetchedAt?: string): string {
  const href = escHtml(safeHref(source.url));
  const linkText = escHtml(format(m.source.link, { credit: source.credit }));
  const fetchedText = escHtml(
    format(fetchedAt ?? m.source.fetchedAt, { time: formatIstTime(source.fetched_at) }),
  );
  return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
}

function renderSessionsDocument(
  sessions: SessionSummary[],
  source: Source | null,
  debatesSource: Source | null,
  siteUrl: string,
): string {
  let bodyContent: string;
  if (source) {
    let items = "";
    for (const session of sessions) {
      const href = escHtml(`/sessions/${encodeURIComponent(String(session.session))}`);
      const rowTitle = escHtml(format(m.session.name, { session: session.session }));
      const ranges = escHtml(
        list(session.sitting_periods.map((p) => formatRange(p.first_date, p.last_date))),
      );
      const countLabel = escHtml(sittingsLabel(session));
      items +=
        `<li><a href="${href}">` +
        `<span class="row-title">${rowTitle}</span>` +
        `<span class="row-sub">${ranges}</span>` +
        `<span class="row-sub">${countLabel}</span>` +
        `</a></li>`;
    }
    bodyContent =
      `<ul class="rows">${items}</ul>` +
      renderSourceNote(source) +
      (debatesSource ? renderSourceNote(debatesSource, m.source.debatesFetchedAt) : "");
  } else {
    bodyContent = `<p class="sub">${escHtml(m.sessions.notLoaded)}</p>`;
  }

  const reportHref = escHtml(
    reportErrorHref(siteUrl, "/sessions", m.footer.issueTitle, m.footer.issueBody),
  );
  const title = `${escHtml(m.sessions.title)} · ${escHtml(m.site.name)}`;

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
    `<h1 class="title">${escHtml(m.sessions.title)}</h1>` +
    `<p class="sub">${escHtml(m.sessions.intro)}</p>` +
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
  const { sessions, source, debates_source } = await getSessions();
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const html = renderSessionsDocument(sessions, source, debates_source, siteUrl);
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
