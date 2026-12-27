// Today: pure-HTML Route Handler (zero client JS on non-sitting days, tiny progressive-
// enhancement inline script for tap-to-load Sansad TV 1 on Sitting days, inline CSS, strong
// ETag / 304). Whether the Lok Sabha sits today, in one of four states, and what is
// published for it. Nothing here says the House is sitting at this moment: the calendar
// cannot tell.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { type DayPapers, type PaperKind, type Published, type Source, type Today, getToday } from "@/lib/api";
import { formatDate, formatIstClock, formatIstTime, formatRange } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages, plural } from "@/lib/messages";
import { reportErrorHref } from "@/lib/report-error";

const m = getMessages();

// Read once at module init from globals.css so there is zero stylesheet drift.
const inlineCss = minifyCss(readFileSync(path.join(process.cwd(), "src/app/globals.css"), "utf8"));

// The hours a Sitting ordinarily runs, 11:00 to 18:00, unless the Speaker directs otherwise
// (rule 12 of the Rules of Procedure and Conduct of Business in Lok Sabha).
const USUAL_HOURS = ["11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00"];

// Static inline script emitted ONLY on Sitting days with a valid live_video URL.
// Keeps YouTube's player (scripts + cookies) unloaded until the citizen taps it;
// without JS, the link opens the player in a new tab.
const SANSAD_TV_SCRIPT =
  `<script>` +
  `document.querySelector("a.video[data-embed]")?.addEventListener("click",e=>{` +
  `if(e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;` +
  `const a=e.currentTarget;try{const u=new URL(a.dataset.embed);` +
  `if(u.protocol!=="https:"&&u.protocol!=="http:")return;` +
  `e.preventDefault();u.searchParams.set("autoplay","1");` +
  `const d=document.createElement("div"),f=document.createElement("iframe");` +
  `d.className="video";f.src=u.toString();f.title=a.dataset.title||"";` +
  `f.allow="autoplay; encrypted-media; picture-in-picture; fullscreen";` +
  `f.allowFullscreen=true;f.referrerPolicy="strict-origin-when-cross-origin";` +
  `d.append(f);a.replaceWith(d);}catch{}});` +
  `</script>`;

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
  return file.replaced_at ? format(m.papers.replaced, { seen, replaced: formatIstTime(file.replaced_at) }) : seen;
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

function hourAfter(start: string): string {
  return `${String((Number(start.slice(0, 2)) + 1) % 24).padStart(2, "0")}${start.slice(2)}`;
}

function renderSourceNote(source: Source, fetchedAt?: string): string {
  const href = escHtml(safeHref(source.url));
  const linkText = escHtml(format(m.source.link, { credit: source.credit }));
  const fetchedText = escHtml(format(fetchedAt ?? m.source.fetchedAt, { time: formatIstTime(source.fetched_at) }));
  return `<p class="source"><a href="${href}">${linkText}</a><span>${fetchedText}</span></p>`;
}

function renderPaperSources(papers: DayPapers): string {
  let out = "";
  if (papers.source) out += renderSourceNote(papers.source, m.source.papersFetchedAt);
  if (papers.uncorrected_debates_source) {
    out += renderSourceNote(papers.uncorrected_debates_source, m.source.uncorrectedFetchedAt);
  }
  return out;
}

function renderPaperButtons(papers: DayPapers, waiting: boolean, label: string): string {
  let items = "";
  for (const paper of papers.papers) {
    const href = escHtml(safeHref(paper.url));
    const name = escHtml(paperName(paper.kind, paper.number));
    const seen = escHtml(seenAt(paper));
    items +=
      `<li><a class="btn" href="${href}">` +
      `<span>${name}<small>${seen}</small></span>` +
      `<span class="go" aria-hidden="true">↗</span>` +
      `</a></li>`;
  }
  if (waiting && papers.source) {
    const waitingText = escHtml(format(m.papers.waiting, { time: formatIstTime(papers.source.fetched_at) }));
    for (const kind of papers.waiting) {
      items += `<li class="btn wait"><span>${escHtml(paperName(kind, null))}<small>${waitingText}</small></span></li>`;
    }
  }
  return `<ul class="papers" aria-label="${escHtml(label)}">${items}</ul>`;
}

function renderDebateHours(papers: DayPapers, usualHours: boolean, label: string): string {
  const published = new Map(papers.uncorrected_debates.map((debate) => [debate.starts.slice(0, 5), debate]));
  const starts = [...new Set([...(usualHours ? USUAL_HOURS : []), ...published.keys()])].sort(inSittingOrder);
  let items = "";
  for (const start of starts) {
    const debate = published.get(start);
    if (debate) {
      const href = escHtml(safeHref(debate.url));
      const hour = escHtml(format(m.papers.hour, { starts: start, ends: debate.ends.slice(0, 5) }));
      const seen = escHtml(seenShort(debate, papers.date));
      items += `<li><a class="chip" href="${href}">${hour} ↗<small>${seen}</small></a></li>`;
    } else {
      const waiting = escHtml(format(m.papers.hourWaiting, { starts: start, ends: hourAfter(start) }));
      items += `<li class="chip wait">${waiting}</li>`;
    }
  }
  if (papers.uncorrected_full_day) {
    const fullDay = papers.uncorrected_full_day;
    const href = escHtml(safeHref(fullDay.url));
    const seen = escHtml(seenShort(fullDay, papers.date));
    items += `<li><a class="chip" href="${href}">${escHtml(m.papers.fullDay)} ↗<small>${seen}</small></a></li>`;
  }
  return `<ul class="chips" aria-label="${escHtml(label)}">${items}</ul>`;
}

function renderDayLine(today: Today): string {
  const parts = [escHtml(formatDate(today.date))];
  if (today.session) {
    const href = escHtml(`/sessions/${encodeURIComponent(String(today.session))}`);
    parts.push(`<a href="${href}">${escHtml(format(m.session.name, { session: today.session }))}</a>`);
  }
  if (today.sitting_day) {
    parts.push(escHtml(format(m.today.sittingDay, today.sitting_day)));
  }
  let out = `<p class="sub">${parts.join(" · ")}</p>`;
  if (today.sitting_period && today.state === "no_sitting") {
    out +=
      `<p class="sub">` +
      escHtml(
        format(m.today.period, {
          number: today.sitting_period.number,
          range: formatRange(today.sitting_period.first_date, today.sitting_period.last_date),
        }),
      ) +
      `</p>`;
  }
  if (today.recess) {
    out +=
      `<p class="sub">` +
      escHtml(
        format(m.today.recess, {
          range: formatRange(today.recess.first_date, today.recess.last_date),
          before: today.recess.after_sitting_period,
          after: today.recess.after_sitting_period + 1,
        }),
      ) +
      `</p>`;
  }
  return out;
}

function renderSittingDay(today: Today): { html: string; needsVideoScript: boolean } {
  let html = "";
  let needsVideoScript = false;
  if (today.live_video) {
    const safeUrl = safeHref(today.live_video.url);
    const hasValidUrl = safeUrl !== "#";
    const escapedUrl = escHtml(safeUrl);
    const targetAttrs = hasValidUrl ? ` target="_blank" rel="noopener noreferrer"` : "";
    const embedAttrs = hasValidUrl
      ? ` data-embed="${escapedUrl}" data-title="${escHtml(m.today.watchTitle)}"`
      : "";
    needsVideoScript = hasValidUrl;
    html +=
      `<a class="video" href="${escapedUrl}"${targetAttrs}${embedAttrs}>` +
      `<span class="play" aria-hidden="true">▶</span>` +
      `${escHtml(m.today.watch)}` +
      `</a>` +
      `<p class="note">${escHtml(m.today.watchNote)}</p>`;
  }

  html += `<p class="question">${escHtml(m.today.plannedQuestion)}</p>`;
  html += today.papers?.source
    ? renderPaperButtons(today.papers, true, m.today.plannedQuestion)
    : `<p class="sub">${escHtml(m.today.notChecked)}</p>`;

  html += `<p class="question">${escHtml(m.today.saidQuestion)}</p>`;
  html += today.papers?.uncorrected_debates_source
    ? renderDebateHours(today.papers, true, m.today.saidQuestion) +
      `<p class="note">${escHtml(m.today.saidNote)}</p>`
    : `<p class="sub">${escHtml(m.papers.debatesNotChecked)}</p>`;

  return { html, needsVideoScript };
}

function renderNextSitting(today: Today): string {
  const next = today.next_sitting;
  const nextSession = today.next_session;
  const away = next ? plural(m.today.daysAway, next.days_away) : "";
  let html = `<p class="question">${escHtml(m.today.nextQuestion)}</p>`;
  if (next && nextSession) {
    html +=
      `<p class="answer next">` +
      escHtml(
        format(m.today.nextSession, {
          session: nextSession.session,
          range: formatRange(nextSession.first_date, nextSession.last_date),
        }),
      ) +
      `</p>` +
      `<p class="sub">${escHtml(format(m.today.firstSitting, { date: formatDate(next.date), away }))}</p>`;
  } else if (next) {
    html +=
      `<p class="answer next">${escHtml(formatDate(next.date))}</p>` +
      `<p class="sub">${escHtml(away)}</p>`;
  } else {
    html += `<p class="sub">${escHtml(m.today.noneAnnounced)}</p>`;
  }

  if (next) {
    html += `<p class="question">${escHtml(m.today.knownQuestion)}</p>`;
    if (!next.papers.source) {
      html += `<p class="sub">${escHtml(m.today.notChecked)}</p>`;
    } else if (next.papers.papers.length > 0) {
      html += renderPaperButtons(next.papers, false, m.today.knownQuestion);
    } else {
      html +=
        `<p class="sub">` +
        escHtml(format(m.today.nothingYet, { time: formatIstTime(next.papers.source.fetched_at) })) +
        `</p>`;
    }
  }
  return html;
}

function renderTodayDocument(today: Today, siteUrl: string): string {
  let bodyContent = "";
  let scriptTag = "";

  if (!today.source) {
    bodyContent =
      `<p class="question">${escHtml(m.today.question)}</p>` +
      `<p class="sub">${escHtml(m.today.notLoaded)}</p>`;
  } else {
    const answerClass = today.state === "sitting_day" ? "answer yes" : "answer";
    const answerText = format(m.today.answers[today.state], { session: today.session ?? "" });
    let stateHtml = "";
    if (today.state === "sitting_day") {
      const sitting = renderSittingDay(today);
      stateHtml = sitting.html;
      if (sitting.needsVideoScript) scriptTag = SANSAD_TV_SCRIPT;
    } else {
      stateHtml = renderNextSitting(today);
    }
    let sources = renderSourceNote(today.source);
    if (today.papers) sources += renderPaperSources(today.papers);
    if (today.state !== "sitting_day" && today.next_sitting) {
      sources += renderPaperSources(today.next_sitting.papers);
    }
    if (today.live_video) {
      sources += renderSourceNote(today.live_video.source, m.source.videoFetchedAt);
    }
    bodyContent =
      `<p class="question">${escHtml(m.today.question)}</p>` +
      `<p class="${answerClass}">${escHtml(answerText)}</p>` +
      renderDayLine(today) +
      `<p class="sub">${escHtml(m.today.calendarNote)}</p>` +
      stateHtml +
      sources;
  }

  const reportHref = escHtml(
    reportErrorHref(siteUrl, "/", m.footer.issueTitle, m.footer.issueBody),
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
    `<main>${bodyContent}</main>` +
    `<footer class="site-footer">` +
    `<p>${escHtml(m.footer.credit)}</p>` +
    `<p><a href="${reportHref}">${escHtml(m.footer.reportError)}</a></p>` +
    `</footer>` +
    scriptTag +
    `</body></html>`
  );
}

export async function GET(request: Request): Promise<Response> {
  const today = await getToday();
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const html = renderTodayDocument(today, siteUrl);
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
