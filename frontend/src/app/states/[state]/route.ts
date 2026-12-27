// A state's Constituencies: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders each Constituency with its sitting MP or marked vacant.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { type ListSources, type Source, type State, findState } from "@/lib/api";
import { formatIstTime } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages, plural } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
const inlineCss = minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8"));

function formatHtml(template: string, values: Record<string, string>): string {
  return template
    .split(/\{(\w+)\}/g)
    .map((part, i) => (i % 2 === 1 && part in values ? values[part] : escHtml(part)))
    .join("");
}

function constituencyCount(total: number, vacant: number): string {
  const constituencies = plural(m.constituency.count, total);
  return vacant ? format(m.constituency.withVacant, { constituencies, vacant }) : constituencies;
}

function renderSourceNote(source: Source, fetchedAt?: string): string {
  const href = escHtml(safeHref(source.url));
  const linkText = escHtml(format(m.source.link, { credit: source.credit }));
  const fetchedText = escHtml(
    format(fetchedAt ?? m.source.fetchedAt, { time: formatIstTime(source.fetched_at) }),
  );
  return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
}

function renderListSourceNotes(sources: ListSources): string {
  return (
    renderSourceNote(sources.members, m.source.membersFetchedAt) +
    (sources.vacant_constituencies
      ? renderSourceNote(sources.vacant_constituencies, m.source.vacanciesFetchedAt)
      : "")
  );
}

function renderDocument(pageTitle: string, mainContent: string, pathname: string, siteUrl: string): string {
  const reportHref = escHtml(
    reportErrorHref(siteUrl, pathname, m.footer.issueTitle, m.footer.issueBody),
  );
  const title = `${escHtml(pageTitle)} · ${escHtml(m.site.name)}`;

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

function renderStateDocument(state: State, siteUrl: string): string {
  const vacant = state.constituencies.filter((c) => c.member === null).length;
  let items = "";
  for (const c of state.constituencies) {
    const page = escHtml(safeHref(`/constituencies/${encodeURIComponent(c.slug)}`));
    if (!c.member) {
      items +=
        `<li>` +
        `<a class="lead" href="${page}">${escHtml(c.name)}</a>` +
        `<small class="vacant">${escHtml(m.constituency.vacant)}</small>` +
        `</li>`;
      continue;
    }
    const memberHref = escHtml(safeHref(`/members/${encodeURIComponent(c.member.slug)}`));
    const memberLink = `<a href="${memberHref}">${escHtml(c.member.name)}</a>`;
    const constituencyLink = `<a href="${page}">${escHtml(c.name)}</a>`;
    const sub = formatHtml(m.constituency.withParty, {
      who: memberLink,
      party: escHtml(c.member.party.name),
    });
    items += `<li><span class="lead">${constituencyLink}</span><small>${sub}</small></li>`;
  }

  const mainContent =
    `<p class="back"><a href="/members#states">${escHtml(m.state.allStates)}</a></p>` +
    `<h1 class="title">${escHtml(state.name)}</h1>` +
    `<p class="sub">${escHtml(constituencyCount(state.constituencies.length, vacant))}</p>` +
    `<ul class="list constituencies">${items}</ul>` +
    (state.sources ? renderListSourceNotes(state.sources) : "");

  return renderDocument(state.name, mainContent, `/states/${encodeURIComponent(state.slug)}`, siteUrl);
}

function renderNotFoundDocument(slug: string, siteUrl: string): string {
  const mainContent =
    `<h1 class="title">${escHtml(m.notFound.title)}</h1>` +
    `<p class="sub">${escHtml(m.notFound.text)}</p>` +
    `<p class="back"><a href="/">${escHtml(m.notFound.home)}</a></p>`;

  return renderDocument(m.notFound.title, mainContent, `/states/${encodeURIComponent(slug)}`, siteUrl);
}

export async function GET(
  request: Request,
  context: { params: Promise<{ state: string }> },
): Promise<Response> {
  // Skip the API call for Next.js client <Link> RSC probes and prefetches; returning
  // non-RSC text/html with no-store triggers an immediate full-page navigation on click.
  if (request.headers.get("rsc") === "1" || request.headers.get("next-router-prefetch") === "1") {
    return new Response(null, {
      status: 200,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  }

  const { state: slug } = await context.params;
  const state = await findState(slug);
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";

  if (!state) {
    const body = Buffer.from(renderNotFoundDocument(slug, siteUrl), "utf8");
    return new Response(body, {
      status: 404,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  }

  const body = Buffer.from(renderStateDocument(state, siteUrl), "utf8");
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
