// Member page: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders a Member's register entry (photo, Constituency, Party, Lok Sabhas, profile),
// Attendance, Questions (folded until opened), Offices, Private Member's Bills, and sources.
import {
  type Member,
  type MemberAttendance,
  type MemberQuestions,
  type QuestionBrief,
  type TimeInHouse,
  findMember,
} from "@/lib/api";
import { formatRange, formatShortDate } from "@/lib/dates";
import { escHtml, safeHref } from "@/lib/html";
import {
  getInlineCss,
  htmlNotFoundResponse,
  htmlOkResponse,
  renderBillList,
  renderBillSources,
  renderDocument,
  renderFormatted,
  renderOffices,
  renderPhoto,
  renderSourceNote,
} from "@/lib/member-html";
import { format, formatWhole, getMessages, list, ordinal, plural, pluralCount } from "@/lib/messages";
import { notApplicable, officeTitle } from "@/lib/offices";

const m = getMessages();
const percent = new Intl.NumberFormat(m.locale, { style: "percent", maximumFractionDigits: 0 });
const inlineCss = getInlineCss();

function renderAttendance(attendance: MemberAttendance, time: TimeInHouse): string {
  const sittings = (count: number) => plural(m.attendance.sittings, count);
  const explained = attendance.not_required.flatMap((n) => (n.office ? [{ ...n, office: n.office }] : []));
  const unexplained = attendance.not_required.filter((n) => n.office === null);
  const notRequired = attendance.not_required.reduce((total, n) => total + n.sittings, 0);
  const average = attendance.house_average;
  const applies = attendance.sittings > 0;
  const leftOut = applies
    ? [
        ...explained.map((n) =>
          format(m.attendance.notRequiredWhile, { sittings: sittings(n.sittings), office: officeTitle(n.office) }),
        ),
        ...unexplained.map((n) => format(m.attendance.notRequired, { sittings: sittings(n.sittings) })),
      ]
    : [];

  let headline: string;
  if (applies) {
    headline =
      `<p class="headline">` +
      escHtml(format(m.attendance.signed, { signed: attendance.signed, sittings: sittings(attendance.sittings) })) +
      `<span class="note">${escHtml(format(m.attendance.share, { share: percent.format(attendance.signed / attendance.sittings) }))}</span>` +
      `</p>`;
  } else {
    headline =
      `<p class="headline">` +
      escHtml(
        explained.length > 0
          ? list(explained.map((n) => notApplicable(n.office)))
          : format(m.attendance.allNotRequired, { sittings: sittings(notRequired) }),
      ) +
      `</p>` +
      (explained.length > 0
        ? `<p class="note">${escHtml(format(m.attendance.allNotRequired, { sittings: sittings(notRequired) }))}</p>`
        : "");
  }

  return (
    `<section class="figure">` +
    `<h2 class="section-title">${escHtml(m.attendance.title)}</h2>` +
    headline +
    (average
      ? `<p>${escHtml(format(m.attendance.houseAverage, { share: percent.format(average.share), members: average.members }))}</p>`
      : "") +
    leftOut.map((text) => `<p class="note">${escHtml(text)}</p>`).join("") +
    `<p class="note">${escHtml(format(m.attendance.timeInHouse, { range: formatRange(time.first_sitting, time.last_sitting) }))}</p>` +
    `<p class="note">${escHtml(m.attendance.measures)}</p>` +
    `<p class="data-up-to">${escHtml(format(m.attendance.dataUpTo, { date: formatShortDate(attendance.data_up_to) }))}</p>` +
    renderSourceNote(attendance.source, m.attendance.fetchedAt) +
    `</section>`
  );
}

function renderQuestionList(questions: QuestionBrief[], asker: string): string {
  const items = questions
    .map((q) => {
      const others = q.askers.filter((a) => a.slug !== asker).map((a) => a.name);
      const details = [
        format(m.question.short, { type: m.question.types[q.type], number: q.number }),
        q.ministry?.name ?? q.ministry_as_given,
        formatShortDate(q.answer_date),
      ];
      return (
        `<li>` +
        `<a class="lead" href="${escHtml(`/questions/${encodeURIComponent(q.slug)}`)}">${escHtml(q.subject)}</a>` +
        `<small>${escHtml(details.join(" · "))}</small>` +
        (others.length > 0
          ? `<small>${escHtml(format(m.questions.with, { names: list(others) }))}</small>`
          : "") +
        `</li>`
      );
    })
    .join("");
  return `<ul class="list questions">${items}</ul>`;
}

function renderQuestions(questions: MemberQuestions, time: TimeInHouse, memberSlug: string): string {
  const sittings = (count: number) => pluralCount(m.questions.sittings, count);
  const count = (n: number) => pluralCount(m.questions.count, n);
  const explained = questions.not_applicable.flatMap((n) => (n.office ? [{ ...n, office: n.office }] : []));
  const unexplained = questions.not_applicable.filter((n) => n.office === null);
  const leftOut = questions.not_applicable.reduce((total, n) => total + n.sittings, 0);
  const average = questions.house_average;
  const applies = questions.sittings > 0;
  const noneAnswered = !applies && questions.not_applicable.length === 0;
  const range = formatRange(time.first_sitting, time.last_sitting);

  let headline: string;
  if (applies) {
    headline =
      `<p class="headline">` +
      escHtml(format(m.questions.asked, { questions: count(questions.asked) })) +
      `<span class="note">${escHtml(
        format(m.questions.split, {
          starred: formatWhole(questions.starred),
          unstarred: formatWhole(questions.unstarred),
        }),
      )}</span>` +
      `</p>`;
  } else if (noneAnswered) {
    headline =
      `<p class="headline">` +
      escHtml(
        format(
          questions.data_up_to < time.first_sitting
            ? m.questions.noneAnsweredYet
            : m.questions.noneAnswered,
          { range },
        ),
      ) +
      `</p>`;
  } else {
    headline =
      `<p class="headline">` +
      escHtml(
        explained.length > 0
          ? list(explained.map((n) => notApplicable(n.office)))
          : format(m.questions.allLeftOut, { sittings: sittings(leftOut) }),
      ) +
      `</p>` +
      (explained.length > 0
        ? `<p class="note">${escHtml(format(m.questions.allLeftOut, { sittings: sittings(leftOut) }))}</p>`
        : "");
  }

  const leftOutNotes = applies
    ? [
        ...explained.map((n) =>
          format(m.questions.leftOutWhile, { sittings: sittings(n.sittings), office: officeTitle(n.office) }),
        ),
        ...unexplained.map((n) => format(m.questions.leftOut, { sittings: sittings(n.sittings) })),
      ]
        .map((text) => `<p class="note">${escHtml(text)}</p>`)
        .join("")
    : "";

  const details =
    questions.questions.length > 0
      ? `<details class="register">` +
        `<summary>${escHtml(format(m.questions.all, { questions: count(questions.questions.length) }))}</summary>` +
        renderQuestionList(questions.questions, memberSlug) +
        `</details>`
      : "";

  return (
    `<section class="figure">` +
    `<h2 class="section-title">${escHtml(m.questions.title)}</h2>` +
    headline +
    (applies && questions.joint > 0
      ? `<p class="note">${escHtml(format(m.questions.joint, { joint: formatWhole(questions.joint) }))}</p>`
      : "") +
    (average
      ? `<p>${escHtml(
          format(m.questions.houseAverage, {
            asked: formatWhole(average.asked),
            starred: formatWhole(average.starred),
            unstarred: formatWhole(average.unstarred),
            members: formatWhole(average.members),
          }),
        )}</p>`
      : "") +
    leftOutNotes +
    (applies
      ? `<p class="note">${escHtml(format(m.questions.measuredOver, { sittings: sittings(questions.sittings), range }))}</p>`
      : "") +
    `<p class="note">${escHtml(m.questions.types)}</p>` +
    `<p class="data-up-to">${escHtml(format(m.questions.dataUpTo, { date: formatShortDate(questions.data_up_to) }))}</p>` +
    renderSourceNote(questions.source, m.questions.memberFetchedAt) +
    details +
    `</section>`
  );
}

function renderMemberMain(member: Member): string {
  const { constituency, party, photo } = member;
  const mpFor = renderFormatted(
    member.sitting ? m.constituency.mpFor : m.constituency.formerMpFor,
    {
      constituency: `<a href="${escHtml(`/constituencies/${encodeURIComponent(constituency.slug)}`)}">${escHtml(constituency.name)}</a>`,
      state: `<a href="${escHtml(`/states/${encodeURIComponent(constituency.state_slug)}`)}">${escHtml(constituency.state)}</a>`,
    },
  );
  const partyNote = member.sitting
    ? format(m.member.partyAsOf, {
        date: formatShortDate(party.as_of),
        since: formatShortDate(party.recorded_since),
      })
    : format(m.member.partyAsListed, { date: formatShortDate(party.as_of) });

  const attendance =
    member.attendance && member.time_in_house
      ? renderAttendance(member.attendance, member.time_in_house)
      : `<h2 class="section-title">${escHtml(m.attendance.title)}</h2><p class="note">${escHtml(m.attendance.notLoaded)}</p>`;

  const questions =
    member.questions && member.time_in_house
      ? renderQuestions(member.questions, member.time_in_house, member.slug)
      : `<h2 class="section-title">${escHtml(m.questions.title)}</h2><p class="note">${escHtml(m.questions.notLoaded)}</p>`;

  return (
    `<div class="entry">` +
    renderPhoto(member.person_slug, member.name, photo) +
    `<div>` +
    `<h1 class="title">${escHtml(member.name)}</h1>` +
    `<p class="mp-for">${mpFor}</p>` +
    (!member.sitting ? `<p class="note">${escHtml(m.member.notSitting)}</p>` : "") +
    `<dl>` +
    `<dt>${escHtml(m.member.party)}</dt>` +
    `<dd>${escHtml(format(m.member.partyName, { name: party.name, short_name: party.short_name }))}` +
    `<span class="note">${escHtml(partyNote)}</span></dd>` +
    `<dt>${escHtml(m.member.lokSabhas)}</dt>` +
    `<dd>${escHtml(list(member.lok_sabhas.map(ordinal)))}</dd>` +
    `<dt>${escHtml(m.member.contact)}</dt>` +
    `<dd><a href="${escHtml(safeHref(member.profile_url))}">${escHtml(m.member.profile)}</a></dd>` +
    `</dl>` +
    `</div>` +
    `</div>` +
    attendance +
    questions +
    (member.offices.length > 0 ? renderOffices(member.offices) : "") +
    (member.private_members_bills.length > 0
      ? renderBillList(m.member.privateMembersBills, member.private_members_bills)
      : "") +
    `<p class="more"><a href="${escHtml(`/people/${encodeURIComponent(member.person_slug)}`)}">${escHtml(m.member.person)}</a></p>` +
    renderSourceNote(member.source, m.source.membersFetchedAt) +
    (member.private_members_bills.length > 0 ? renderBillSources(member.bills_sources) : "")
  );
}

export async function GET(request: Request, ctx: RouteContext<"/members/[member]">): Promise<Response> {
  const { member: slug } = await ctx.params;
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const member = await findMember(slug);
  if (!member) {
    return htmlNotFoundResponse(`/members/${encodeURIComponent(slug)}`, siteUrl, inlineCss);
  }
  const title = format(m.member.title, { name: member.name, constituency: member.constituency.name });
  const mainHtml = renderMemberMain(member);
  const html = renderDocument(
    title,
    mainHtml,
    `/members/${encodeURIComponent(member.slug)}`,
    siteUrl,
    inlineCss,
  );
  return htmlOkResponse(request, html);
}
