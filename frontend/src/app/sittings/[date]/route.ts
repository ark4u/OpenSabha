// A Sitting: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders its date, Session and Sitting period, Bills that moved, official papers and
// uncorrected debates, Attendance register (<details>/<summary>), and Sitting Questions.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import {
  type AttendanceCode,
  type BillStage,
  type DayPapers,
  type PaperKind,
  type Published,
  type QuestionBrief,
  type Sitting,
  type SittingAttendance,
  type SittingAttendanceEntry,
  type SittingQuestions,
  type Source,
  attendanceCodes,
  findSitting,
} from "@/lib/api";
import { billNumber, stageTitle } from "@/lib/bills";
import { formatDate, formatIstClock, formatIstTime, formatRange, formatShortDate } from "@/lib/dates";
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

function formatWithLink(message: string, key: string, url: string, label: string): string {
  const link = `<a href="${escHtml(safeHref(url))}">${escHtml(label)}</a>`;
  return message
    .split(/\{(\w+)\}/g)
    .map((part, i) => (i % 2 === 1 && part === key ? link : escHtml(part)))
    .join("");
}

function paperName(kind: PaperKind, number: number | null): string {
  const name = format(m.papers.kinds[kind], { number: number ?? "" });
  return number !== null && kind !== "supplementary_list_of_business"
    ? format(m.papers.anotherFile, { name, number })
    : name;
}

function seenAt(file: Published): string {
  const seen = file.first_seen_at
    ? format(m.papers.firstSeen, { time: formatIstTime(file.first_seen_at) })
    : m.papers.foundLate;
  return file.replaced_at
    ? format(m.papers.replaced, { seen, replaced: formatIstTime(file.replaced_at) })
    : seen;
}

function seenShort(file: Published, isoDate: string): string {
  return file.first_seen_at
    ? format(m.papers.seen, { time: formatIstClock(file.first_seen_at, isoDate) })
    : m.papers.seenLate;
}

function inSittingOrder(a: string, b: string): number {
  const key = (start: string) => `${start < "06:00" ? 1 : 0}${start}`;
  return key(a).localeCompare(key(b));
}

function renderMovedBills(movedBills: { bill: Sitting["bills"][number]["bill"]; stages: BillStage[] }[]): string {
  if (movedBills.length === 0) return "";
  let items = "";
  for (const moved of movedBills) {
    const { bill } = moved;
    const href = escHtml(`/bills/${encodeURIComponent(bill.slug)}`);
    const detail = list(moved.stages.map(stageTitle));
    items +=
      `<li><a href="${href}">` +
      `<span class="row-title">${escHtml(bill.title)}</span>` +
      `<span class="row-sub">${escHtml(billNumber(bill))} · ${escHtml(m.bill.kinds[bill.kind])}</span>` +
      `<span class="row-sub">${escHtml(detail)}</span>` +
      `</a></li>`;
  }
  return `<h2 class="section-title">${escHtml(m.sitting.bills)}</h2><ul class="rows bills">${items}</ul>`;
}

function renderPaperButtons(papers: DayPapers): string {
  const checked = papers.source;
  if (!checked) return "";
  let items = "";
  for (const paper of papers.papers) {
    items +=
      `<li><a class="btn" href="${escHtml(safeHref(paper.url))}">` +
      `<span>${escHtml(paperName(paper.kind, paper.number))}<small>${escHtml(seenAt(paper))}</small></span>` +
      `<span class="go" aria-hidden="true">↗</span>` +
      `</a></li>`;
  }
  for (const kind of papers.waiting) {
    const waitingText = format(m.papers.waiting, { time: formatIstTime(checked.fetched_at) });
    items +=
      `<li class="btn wait"><span>${escHtml(paperName(kind, null))}` +
      `<small>${escHtml(waitingText)}</small></span></li>`;
  }
  return `<ul class="papers" aria-label="${escHtml(m.papers.title)}">${items}</ul>`;
}

function renderDebateHours(papers: DayPapers): string {
  const published = new Map(
    papers.uncorrected_debates.map((debate) => [debate.starts.slice(0, 5), debate]),
  );
  const starts = [...published.keys()].sort(inSittingOrder);
  let items = "";
  for (const start of starts) {
    const debate = published.get(start);
    if (!debate) continue;
    const label = format(m.papers.hour, { starts: start, ends: debate.ends.slice(0, 5) });
    items +=
      `<li><a class="chip" href="${escHtml(safeHref(debate.url))}">` +
      `${escHtml(label)} ↗<small>${escHtml(seenShort(debate, papers.date))}</small>` +
      `</a></li>`;
  }
  if (papers.uncorrected_full_day) {
    items +=
      `<li><a class="chip" href="${escHtml(safeHref(papers.uncorrected_full_day.url))}">` +
      `${escHtml(m.papers.fullDay)} ↗<small>${escHtml(seenShort(papers.uncorrected_full_day, papers.date))}</small>` +
      `</a></li>`;
  }
  return `<ul class="chips" aria-label="${escHtml(m.papers.debatesTitle)}">${items}</ul>`;
}

function renderAttendance(attendance: SittingAttendance): string {
  const members = (count: number) => plural(m.attendance.members, count);
  const summary = format(m.attendance.sittingSummary, {
    signed: members(attendance.signed),
    notSigned: members(attendance.not_signed),
    notRequired: members(attendance.not_required),
  });
  const byCode = new Map<AttendanceCode, SittingAttendanceEntry[]>();
  for (const entry of attendance.entries) {
    const group = byCode.get(entry.code);
    if (group) group.push(entry);
    else byCode.set(entry.code, [entry]);
  }
  let groups = "";
  for (const code of attendanceCodes) {
    const entries = byCode.get(code);
    if (!entries || entries.length === 0) continue;
    let items = "";
    for (const entry of entries) {
      items +=
        `<li><a href="${escHtml(`/members/${encodeURIComponent(entry.slug)}`)}">` +
        `${escHtml(entry.name)}</a><small>${escHtml(entry.constituency)}</small></li>`;
    }
    groups +=
      `<details class="register">` +
      `<summary>${escHtml(m.attendance.codes[code])} <span class="code">${escHtml(code)}</span> · ${entries.length}</summary>` +
      `<ul class="list">${items}</ul>` +
      `</details>`;
  }
  return (
    `<section class="figure">` +
    `<h2 class="section-title">${escHtml(m.attendance.sittingTitle)}</h2>` +
    `<p>${escHtml(summary)}</p>` +
    groups +
    renderSourceNote(attendance.source, m.attendance.dayFetchedAt) +
    `</section>`
  );
}

function renderQuestionList(questions: QuestionBrief[]): string {
  let items = "";
  for (const q of questions) {
    const details = [
      format(m.question.short, { type: m.question.types[q.type], number: q.number }),
      q.ministry?.name ?? q.ministry_as_given,
    ];
    const others = q.askers.map((a) => a.name);
    items +=
      `<li>` +
      `<a class="lead" href="${escHtml(`/questions/${encodeURIComponent(q.slug)}`)}">${escHtml(q.subject)}</a>` +
      `<small>${escHtml(details.join(" · "))}</small>` +
      (others.length > 0 ? `<small>${escHtml(list(others))}</small>` : "") +
      `</li>`;
  }
  return `<ul class="list questions">${items}</ul>`;
}

function renderQuestions(date: string, questions: SittingQuestions): string {
  const starred = questions.questions.filter((q) => q.type === "STARRED");
  const unstarred = questions.questions.filter((q) => q.type === "UNSTARRED");
  const counts =
    questions.answered > 0
      ? `<p>${escHtml(
          format(m.questions.answered, {
            questions: pluralCount(m.questions.count, questions.answered),
            split: format(m.questions.split, {
              starred: formatWhole(questions.starred),
              unstarred: formatWhole(questions.unstarred),
            }),
          }),
        )}</p>`
      : `<p class="note">${escHtml(
          date > questions.data_up_to ? m.questions.sittingNotPublished : m.questions.sittingNone,
        )}</p>`;
  const starredHtml =
    starred.length > 0
      ? `<details class="register">` +
        `<summary>${escHtml(format(m.questions.starredList, { count: formatWhole(starred.length) }))}</summary>` +
        renderQuestionList(starred) +
        `</details>`
      : "";
  const unstarredHtml =
    unstarred.length > 0
      ? `<details class="register">` +
        `<summary>${escHtml(format(m.questions.unstarredList, { count: formatWhole(unstarred.length) }))}</summary>` +
        renderQuestionList(unstarred) +
        `</details>`
      : "";
  const dataUpTo = format(m.questions.dataUpTo, { date: formatShortDate(questions.data_up_to) });
  return (
    `<section class="figure">` +
    `<h2 class="section-title">${escHtml(m.questions.sittingTitle)}</h2>` +
    counts +
    starredHtml +
    unstarredHtml +
    `<p class="data-up-to">${escHtml(dataUpTo)}</p>` +
    renderSourceNote(questions.source, m.questions.fetchedAt) +
    `</section>`
  );
}

function renderDocument(mainContent: string, pathname: string, siteUrl: string): string {
  const reportHref = escHtml(
    reportErrorHref(siteUrl, pathname, m.footer.issueTitle, m.footer.issueBody),
  );
  return (
    `<!DOCTYPE html><html lang="en"><head>` +
    `<meta charset="utf-8">` +
    `<meta name="viewport" content="width=device-width, initial-scale=1">` +
    `<title>${escHtml(m.site.name)}</title>` +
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

function renderSittingMain(sitting: Sitting): string {
  const period = sitting.sitting_period;
  const papers = sitting.papers;
  const backHref = escHtml(`/sessions/${encodeURIComponent(String(sitting.session))}`);
  const backText = format(m.sitting.back, { session: sitting.session });
  const periodHtml = period
    ? `<p class="sub">${escHtml(
        format(m.sitting.period, {
          number: period.number,
          range: formatRange(period.first_date, period.last_date),
        }),
      )}</p>`
    : "";
  const papersHtml = papers.source
    ? renderPaperButtons(papers)
    : `<p class="sub">${formatWithLink(m.papers.notCollected, "calendar", papers.papers_page, m.papers.calendar)}</p>`;
  const debatesHtml = papers.uncorrected_debates_source
    ? `<h2 class="section-title">${escHtml(m.papers.debatesTitle)}</h2>` +
      (papers.uncorrected_debates.length || papers.uncorrected_full_day
        ? renderDebateHours(papers)
        : `<p class="sub">${escHtml(
            format(m.papers.noDebates, { time: formatIstTime(papers.uncorrected_debates_source.fetched_at) }),
          )}</p>`)
    : "";
  const attendanceHtml = sitting.attendance
    ? renderAttendance(sitting.attendance)
    : `<h2 class="section-title">${escHtml(m.attendance.sittingTitle)}</h2>` +
      `<p class="note">${escHtml(m.attendance.sittingNotLoaded)}</p>`;
  const questionsHtml = sitting.questions
    ? renderQuestions(sitting.date, sitting.questions)
    : `<h2 class="section-title">${escHtml(m.questions.sittingTitle)}</h2>` +
      `<p class="note">${escHtml(m.questions.notLoadedYet)}</p>`;

  return (
    `<p class="back"><a href="${backHref}">${escHtml(backText)}</a></p>` +
    `<h1 class="title">${escHtml(formatDate(sitting.date))}</h1>` +
    `<p class="sub">${escHtml(format(m.session.name, { session: sitting.session }))}</p>` +
    periodHtml +
    renderMovedBills(sitting.bills) +
    (sitting.source ? renderSourceNote(sitting.source) : "") +
    (sitting.debates_source ? renderSourceNote(sitting.debates_source, m.source.debatesFetchedAt) : "") +
    (sitting.bills.length > 0
      ? sitting.bills_sources.map((s) => renderSourceNote(s, m.source.billsFetchedAt)).join("")
      : "") +
    `<h2 class="section-title">${escHtml(m.papers.title)}</h2>` +
    papersHtml +
    debatesHtml +
    (papers.source ? renderSourceNote(papers.source, m.source.papersFetchedAt) : "") +
    (papers.uncorrected_debates_source
      ? renderSourceNote(papers.uncorrected_debates_source, m.source.uncorrectedFetchedAt)
      : "") +
    attendanceHtml +
    questionsHtml
  );
}

function renderNotFoundMain(): string {
  return (
    `<h1 class="title">${escHtml(m.notFound.title)}</h1>` +
    `<p class="sub">${escHtml(m.notFound.text)}</p>` +
    `<p class="back"><a href="/">${escHtml(m.notFound.home)}</a></p>`
  );
}

export async function GET(
  request: Request,
  context: { params: Promise<{ date: string }> },
): Promise<Response> {
  const { date } = await context.params;
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const sitting = await findSitting(date);
  if (!sitting) {
    const html = renderDocument(
      renderNotFoundMain(),
      `/sittings/${encodeURIComponent(date)}`,
      siteUrl,
    );
    return new Response(html, {
      status: 404,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
      },
    });
  }

  const html = renderDocument(
    renderSittingMain(sitting),
    `/sittings/${encodeURIComponent(sitting.date)}`,
    siteUrl,
  );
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
