// A Question's page: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders its subject, every MP who asked it, its Ministry, its type and the day it was
// answered, and links to the official question and answer in English and Hindi. The subject
// is shown; the question and answer are linked, never reproduced (ADR 0004).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { type Question, type Source, findQuestion } from "@/lib/api";
import { formatDate, formatIstTime, formatShortDate } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages, list } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
const inlineCss = minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8"));

function renderDocument(title: string, mainHtml: string, pathname: string, siteUrl: string): string {
  const reportHref = escHtml(
    reportErrorHref(siteUrl, pathname, m.footer.issueTitle, m.footer.issueBody),
  );
  return (
    `<!DOCTYPE html><html lang="en"><head>` +
    `<meta charset="utf-8">` +
    `<meta name="viewport" content="width=device-width, initial-scale=1">` +
    `<title>${escHtml(title)} · ${escHtml(m.site.name)}</title>` +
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

function renderNotFound(pathname: string, siteUrl: string): string {
  const mainHtml =
    `<h1 class="title">${escHtml(m.notFound.title)}</h1>` +
    `<p class="sub">${escHtml(m.notFound.text)}</p>` +
    `<p class="back"><a href="/">${escHtml(m.notFound.home)}</a></p>`;
  return renderDocument(m.notFound.title, mainHtml, pathname, siteUrl);
}

function renderSourceNote(source: Source, fetchedAt?: string): string {
  const href = escHtml(safeHref(source.url));
  const linkText = escHtml(format(m.source.link, { credit: source.credit }));
  const fetchedText = escHtml(
    format(fetchedAt ?? m.source.fetchedAt, { time: formatIstTime(source.fetched_at) }),
  );
  return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
}

function renderQuestionDocument(question: Question, siteUrl: string): string {
  const type = m.question.types[question.type];
  const printed = question.askers_as_given;
  const sessionHref = escHtml(safeHref(`/sessions/${encodeURIComponent(String(question.session))}`));
  const sittingHref = escHtml(safeHref(`/sittings/${encodeURIComponent(question.answer_date)}`));

  const backLink = question.at_sitting
    ? `<a href="${sittingHref}">${escHtml(format(m.question.back, { date: formatShortDate(question.answer_date) }))}</a>`
    : `<a href="${sessionHref}">${escHtml(format(m.question.backToSession, { session: question.session }))}</a>`;

  const askersList = question.askers
    .map(
      (asker) =>
        `<li><a href="${escHtml(safeHref(`/members/${encodeURIComponent(asker.slug)}`))}">${escHtml(asker.name)}</a></li>`,
    )
    .join("");
  const jointNote =
    question.askers.length > 1 ? `<span class="note">${escHtml(m.question.joint)}</span>` : "";
  const printedNote =
    printed.length === 0
      ? `<span class="note">${escHtml(m.question.noNames)}</span>`
      : printed.length !== question.askers.length
        ? `<span class="note">${escHtml(format(m.question.notMatched, { names: list(printed) }))}</span>`
        : "";

  const ministryValue = question.ministry
    ? `<a href="${escHtml(safeHref(`/ministries/${encodeURIComponent(question.ministry.slug)}`))}">${escHtml(question.ministry.name)}</a>`
    : escHtml(question.ministry_as_given);

  const answeredValue = question.at_sitting
    ? `<a href="${sittingHref}">${escHtml(formatDate(question.answer_date))}</a>`
    : `${escHtml(formatDate(question.answer_date))}<span class="note">${escHtml(m.question.notASitting)}</span>`;

  let officialLinks = "";
  if (question.pdf_url || question.pdf_url_hindi) {
    officialLinks =
      `<ul>` +
      (question.pdf_url
        ? `<li><a href="${escHtml(safeHref(question.pdf_url))}">${escHtml(m.question.english)}</a></li>`
        : "") +
      (question.pdf_url_hindi
        ? `<li><a href="${escHtml(safeHref(question.pdf_url_hindi))}" hreflang="hi">${escHtml(m.question.hindi)}</a></li>`
        : "") +
      `</ul>`;
  } else {
    officialLinks = escHtml(m.question.noLinks);
  }

  const mainHtml =
    `<p class="back">${backLink}</p>` +
    `<h1 class="title">${escHtml(question.subject)}</h1>` +
    `<p class="sub">${escHtml(format(m.question.title, { type, number: question.number }))} · <a href="${sessionHref}">${escHtml(format(m.question.session, { session: question.session }))}</a></p>` +
    `<dl class="facts">` +
    `<dt>${escHtml(m.question.askedBy)}</dt><dd><ul>${askersList}</ul>${jointNote}${printedNote}</dd>` +
    `<dt>${escHtml(m.question.ministry)}</dt><dd>${ministryValue}</dd>` +
    `<dt>${escHtml(m.question.answered)}</dt><dd>${answeredValue}</dd>` +
    `<dt>${escHtml(m.question.type)}</dt><dd>${escHtml(m.question.typeNotes[question.type])}</dd>` +
    `<dt>${escHtml(m.question.official)}</dt><dd>${officialLinks}<span class="note">${escHtml(m.question.linksNote)}</span></dd>` +
    `</dl>` +
    renderSourceNote(question.source, m.question.fetchedAt);

  return renderDocument(
    question.subject,
    mainHtml,
    `/questions/${encodeURIComponent(question.slug)}`,
    siteUrl,
  );
}

export async function GET(
  request: Request,
  context: { params: Promise<{ question: string }> },
): Promise<Response> {
  const { question: slug } = await context.params;
  const question = await findQuestion(slug);
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";

  if (!question) {
    const body = Buffer.from(
      renderNotFound(`/questions/${encodeURIComponent(slug)}`, siteUrl),
      "utf8",
    );
    return new Response(body, {
      status: 404,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  }

  const body = Buffer.from(renderQuestionDocument(question, siteUrl), "utf8");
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
