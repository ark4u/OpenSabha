// A Ministry's page: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// The Ministers who answer for it today, most senior first, each since the date the official
// record gives, and its Government Bills; then the Questions put to it and answered, counted
// by Session, with one Session's listed: the latest, or the one chosen.
import { type BillBrief, type MinistryHolder, type QuestionBrief, findMinistry } from "@/lib/api";
import { billNumber, billStatus } from "@/lib/bills";
import { formatShortDate } from "@/lib/dates";
import { escHtml, safeHref } from "@/lib/html";
import { format, getMessages, list, pluralCount } from "@/lib/messages";
import { officePeriod, officeTitle } from "@/lib/offices";
import { htmlResponse, notFoundResponse, renderDocument, renderSourceNote } from "../render";

const m = getMessages();

// content-visibility skips layout/paint for offscreen Bill and Question rows.
const extraCss =
  ".bills>li{content-visibility:auto;contain-intrinsic-block-size:auto 118px}" +
  ".questions>li{content-visibility:auto;contain-intrinsic-block-size:auto 84px}";

function renderMinisters(ministers: MinistryHolder[]): string {
  if (ministers.length === 0) {
    return `<p class="sub">${escHtml(m.ministries.nobody)}</p>`;
  }
  let items = "";
  for (const minister of ministers) {
    const personHref = escHtml(`/people/${encodeURIComponent(minister.person.slug)}`);
    const title = escHtml(officeTitle({ kind: "minister", level: minister.level }));
    const period = escHtml(officePeriod({ first_date: minister.first_date, last_date: null }));
    const sourceHref = escHtml(safeHref(minister.source.url));
    const sourceText = escHtml(format(m.source.link, { credit: minister.source.credit }));
    items +=
      `<li>` +
      `<a class="lead" href="${personHref}">${escHtml(minister.person.name)}</a>` +
      `${title}` +
      `<small>${period} · <a href="${sourceHref}">${sourceText}</a></small>` +
      `</li>`;
  }
  return `<ul class="list">${items}</ul>`;
}

function renderBillList(title: string, bills: BillBrief[]): string {
  const heading = `<h2 class="section-title">${escHtml(title)}</h2>`;
  if (bills.length === 0) return heading;
  let items = "";
  for (const bill of bills) {
    const href = escHtml(`/bills/${encodeURIComponent(bill.slug)}`);
    const meta = `${escHtml(billNumber(bill))} · ${escHtml(m.bill.kinds[bill.kind])}`;
    const introduced = format(m.bill.introduced, { date: formatShortDate(bill.introduced_date) });
    const status = `${escHtml(introduced)} · ${escHtml(billStatus(bill))}`;
    items +=
      `<li><a href="${href}">` +
      `<span class="row-title">${escHtml(bill.title)}</span>` +
      `<span class="row-sub">${meta}</span>` +
      `<span class="row-sub">${status}</span>` +
      `</a></li>`;
  }
  return `${heading}<ul class="rows bills">${items}</ul>`;
}

function renderQuestionList(questions: QuestionBrief[]): string {
  let items = "";
  for (const q of questions) {
    const href = escHtml(`/questions/${encodeURIComponent(q.slug)}`);
    const details = [
      format(m.question.short, { type: m.question.types[q.type], number: q.number }),
      formatShortDate(q.answer_date),
    ];
    const askers = q.askers.map((a) => a.name);
    items +=
      `<li>` +
      `<a class="lead" href="${href}">${escHtml(q.subject)}</a>` +
      `<small>${escHtml(details.join(" · "))}</small>` +
      (askers.length > 0 ? `<small>${escHtml(list(askers))}</small>` : "") +
      `</li>`;
  }
  return `<ul class="list questions">${items}</ul>`;
}

export async function GET(
  request: Request,
  context: { params: Promise<{ ministry: string }> },
): Promise<Response> {
  const url = new URL(request.url);
  // Match Next.js searchParams behavior: invalid or repeated ?session= falls back to latest.
  const sessionValues = url.searchParams.getAll("session");
  const session =
    sessionValues.length === 1 && /^\d+$/.test(sessionValues[0]) ? sessionValues[0] : undefined;

  const { ministry: ministrySlug } = await context.params;
  const ministry = await findMinistry(ministrySlug, session);
  if (!ministry) {
    return notFoundResponse(`${url.pathname}${url.search}`);
  }

  const questions = ministry.questions;
  const count = (n: number) => pluralCount(m.questions.count, n);

  let questionsBody: string;
  if (questions === null) {
    questionsBody = `<p class="note">${escHtml(m.questions.notLoadedYet)}</p>`;
  } else if (questions.sessions.length === 0) {
    questionsBody = `<p class="note">${escHtml(m.questions.ministryNone)}</p>`;
  } else {
    const encodedSlug = encodeURIComponent(ministry.slug);
    const sessionItems = questions.sessions
      .map(({ session: s, answered }) => {
        const label = escHtml(format(m.questions.ministrySession, { session: s, questions: count(answered) }));
        if (s === questions.session) {
          return `<li><strong aria-current="page">${label}</strong></li>`;
        }
        return `<li><a href="${escHtml(`/ministries/${encodedSlug}?session=${s}`)}">${label}</a></li>`;
      })
      .join("");

    questionsBody =
      `<p class="note">${escHtml(m.questions.ministryIntro)}</p>` +
      `<ul class="sessions-picked">${sessionItems}</ul>` +
      (questions.session !== null
        ? `<h3 class="listed">${escHtml(format(m.questions.ministryListed, { session: questions.session }))}</h3>` +
          renderQuestionList(questions.questions)
        : "");
  }

  const questionsFooter = questions
    ? `<p class="data-up-to">${escHtml(format(m.questions.dataUpTo, { date: formatShortDate(questions.data_up_to) }))}</p>` +
      renderSourceNote(questions.source, m.questions.fetchedAt)
    : "";

  const main =
    `<p class="back"><a href="/ministries">${escHtml(m.ministry.back)}</a></p>` +
    `<h1 class="title">${escHtml(ministry.name)}</h1>` +
    `<h2 class="section-title">${escHtml(m.ministry.ministers)}</h2>` +
    renderMinisters(ministry.ministers) +
    (ministry.bills.length > 0 ? renderBillList(m.ministry.bills, ministry.bills) : "") +
    (ministry.source ? renderSourceNote(ministry.source, m.source.councilFetchedAt) : "") +
    (ministry.bills.length > 0
      ? ministry.bills_sources.map((s) => renderSourceNote(s, m.source.billsFetchedAt)).join("")
      : "") +
    `<section class="figure">` +
    `<h2 class="section-title">${escHtml(m.questions.ministryTitle)}</h2>` +
    questionsBody +
    questionsFooter +
    `</section>`;

  const html = renderDocument({
    title: ministry.name,
    main,
    reportPath: `/ministries/${encodeURIComponent(ministry.slug)}${url.search}`,
    extraCss,
  });

  return htmlResponse(request, html);
}
