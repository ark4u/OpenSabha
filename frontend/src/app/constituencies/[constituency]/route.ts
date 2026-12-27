// A Constituency: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Shows who held the Constituency over the 18th Lok Sabha and when, with its Vacancies.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import {
  type ConstituencyMember,
  type ConstituencyPage,
  type ListSources,
  type Source,
  type Vacancy,
  findConstituency,
} from "@/lib/api";
import { formatIstTime, formatRange, formatShortDate } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages, plural } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
const inlineCss = minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8"));

type Row = { first: string | null; member?: ConstituencyMember; vacancy?: Vacancy };
// Sorts after every date: an MP not yet in any attendance list.
const NOT_YET_SAT = "9999-12-31";

function formatHtml(template: string, values: Record<string, string>): string {
  return template
    .split(/\{(\w+)\}/g)
    .map((part, i) => (i % 2 === 1 && part in values ? values[part] : escHtml(part)))
    .join("");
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

function describeVacancy(vacancy: Vacancy): string {
  const date = formatShortDate(vacancy.since);
  const since = vacancy.since_source
    ? format(m.constituency.sinceVacated, { date })
    : format(m.constituency.sinceSitting, { date });
  const missed = vacancy.sittings
    ? format(m.constituency.missedSittings, { sittings: plural(m.attendance.sittings, vacancy.sittings) })
    : m.constituency.noSittingMissed;
  return vacancy.until
    ? format(m.constituency.vacancyUntil, { since, until: formatShortDate(vacancy.until), missed })
    : format(m.constituency.vacancyOpen, { since, missed });
}

function renderConstituencyDocument(found: ConstituencyPage, siteUrl: string): string {
  const open = found.member ? undefined : found.vacancies.find((vacancy) => vacancy.until === null);
  const rows: Row[] = [
    ...found.members.map((member) => ({ first: member.time_in_house?.first_sitting ?? null, member })),
    ...found.vacancies.map((vacancy) => ({ first: vacancy.since, vacancy })),
  ].sort((a, b) => (a.first ?? NOT_YET_SAT).localeCompare(b.first ?? NOT_YET_SAT));

  const subHtml = found.member
    ? formatHtml(m.constituency.held, {
        name: `<a href="${escHtml(safeHref(`/members/${encodeURIComponent(found.member.slug)}`))}">${escHtml(found.member.name)}</a>`,
      })
    : `<span class="vacant">${escHtml(
        open ? format(m.constituency.vacantSince, { date: formatShortDate(open.since) }) : m.constituency.vacant,
      )}</span>`;

  let items = "";
  for (const row of rows) {
    if (row.member) {
      const memberHref = escHtml(safeHref(`/members/${encodeURIComponent(row.member.slug)}`));
      const dates = row.member.time_in_house
        ? format(m.constituency.memberDates, {
            party: row.member.party.name,
            range: formatRange(row.member.time_in_house.first_sitting, row.member.time_in_house.last_sitting),
          })
        : format(m.constituency.noDates, { party: row.member.party.name });
      const suffix = !row.member.sitting ? ` · ${m.constituency.former}` : "";
      items +=
        `<li>` +
        `<a class="lead" href="${memberHref}">${escHtml(row.member.name)}</a>` +
        `<small>${escHtml(dates + suffix)}</small>` +
        `</li>`;
    } else if (row.vacancy) {
      items +=
        `<li>` +
        `<span class="lead vacant">${escHtml(m.constituency.vacancy)}</span>` +
        `<small>${escHtml(describeVacancy(row.vacancy))}</small>` +
        (row.vacancy.since_source
          ? renderSourceNote(row.vacancy.since_source, m.constituency.vacatedFetchedAt)
          : "") +
        `</li>`;
    }
  }

  const stateHref = escHtml(safeHref(`/states/${encodeURIComponent(found.state_slug)}`));
  const mainContent =
    `<p class="back"><a href="${stateHref}">${escHtml(found.state)}</a></p>` +
    `<h1 class="title">${escHtml(found.name)}</h1>` +
    `<p class="sub">${subHtml}</p>` +
    `<h2 class="section-title">${escHtml(m.constituency.members)}</h2>` +
    `<ul class="list constituencies tenures">${items}</ul>` +
    `<p class="note">${escHtml(m.constituency.datesNote)}</p>` +
    (found.data_up_to
      ? `<p class="data-up-to">${escHtml(format(m.attendance.dataUpTo, { date: formatShortDate(found.data_up_to) }))}</p>`
      : "") +
    (found.sources ? renderListSourceNotes(found.sources) : "") +
    (found.attendance_source ? renderSourceNote(found.attendance_source, m.attendance.fetchedAt) : "");

  const pageTitle = format(m.constituency.page, { constituency: found.name, state: found.state });
  return renderDocument(pageTitle, mainContent, `/constituencies/${encodeURIComponent(found.slug)}`, siteUrl);
}

function renderNotFoundDocument(slug: string, siteUrl: string): string {
  const mainContent =
    `<h1 class="title">${escHtml(m.notFound.title)}</h1>` +
    `<p class="sub">${escHtml(m.notFound.text)}</p>` +
    `<p class="back"><a href="/">${escHtml(m.notFound.home)}</a></p>`;

  return renderDocument(
    m.notFound.title,
    mainContent,
    `/constituencies/${encodeURIComponent(slug)}`,
    siteUrl,
  );
}

export async function GET(
  request: Request,
  context: { params: Promise<{ constituency: string }> },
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

  const { constituency: slug } = await context.params;
  const found = await findConstituency(slug);
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";

  if (!found) {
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

  const body = Buffer.from(renderConstituencyDocument(found, siteUrl), "utf8");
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
