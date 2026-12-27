// Person page: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Gathers a Person's Lok Sabha Memberships, Offices, and Government Bills in their charge;
// Rajya Sabha Ministers show name, credited photo, Offices, and Government Bills.
import { type Person, findPerson } from "@/lib/api";
import { escHtml, safeHref } from "@/lib/html";
import {
  getInlineCss,
  htmlNotFoundResponse,
  htmlOkResponse,
  renderBillList,
  renderBillSources,
  renderDocument,
  renderOffices,
  renderPhoto,
  renderSourceNote,
} from "@/lib/member-html";
import { format, getMessages, ordinal } from "@/lib/messages";

const m = getMessages();
const inlineCss = getInlineCss();

function renderPersonMain(person: Person): string {
  const rajyaSabha = person.house === "RS";
  let memberships = "";
  if (rajyaSabha) {
    memberships = `<p class="sub">${escHtml(m.person.noRecord)}</p>`;
  } else if (person.memberships.length > 0) {
    const items = person.memberships
      .map((membership) => {
        const href = escHtml(`/members/${encodeURIComponent(membership.slug)}`);
        const label = escHtml(format(m.person.lokSabha, { lokSabha: ordinal(membership.lok_sabha) }));
        const sub = escHtml(
          format(membership.sitting ? m.constituency.mpFor : m.constituency.formerMpFor, {
            constituency: membership.constituency.name,
            state: membership.constituency.state,
          }),
        );
        return `<li><a class="lead" href="${href}">${label}</a><small>${sub}</small></li>`;
      })
      .join("");
    memberships = `<h2 class="section-title">${escHtml(m.person.memberships)}</h2><ul class="list">${items}</ul>`;
  }

  return (
    `<div class="entry">` +
    renderPhoto(person.slug, person.name, person.photo) +
    `<div>` +
    `<h1 class="title">${escHtml(person.name)}</h1>` +
    (rajyaSabha ? `<p class="mp-for">${escHtml(m.person.rajyaSabha)}</p>` : "") +
    `<dl>` +
    `<dt>${escHtml(m.member.contact)}</dt>` +
    `<dd><a href="${escHtml(safeHref(person.profile_url))}">${escHtml(m.member.profile)}</a></dd>` +
    `</dl>` +
    `</div>` +
    `</div>` +
    memberships +
    (person.offices.length > 0 ? renderOffices(person.offices) : "") +
    (person.bills_in_charge.length > 0
      ? renderBillList(m.person.billsInCharge, person.bills_in_charge)
      : "") +
    (person.source
      ? renderSourceNote(
          person.source,
          rajyaSabha ? m.source.councilFetchedAt : m.source.membersFetchedAt,
        )
      : "") +
    (person.bills_in_charge.length > 0 ? renderBillSources(person.bills_sources) : "")
  );
}

export async function GET(request: Request, ctx: RouteContext<"/people/[person]">): Promise<Response> {
  const { person: slug } = await ctx.params;
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const person = await findPerson(slug);
  if (!person) {
    return htmlNotFoundResponse(`/people/${encodeURIComponent(slug)}`, siteUrl, inlineCss);
  }
  // The address starts with their number; the name after it follows any change of name.
  if (slug !== person.slug) {
    return new Response(null, {
      status: 308,
      headers: {
        Location: `/people/${encodeURIComponent(person.slug)}`,
        "X-Content-Type-Options": "nosniff",
      },
    });
  }
  const mainHtml = renderPersonMain(person);
  const html = renderDocument(
    person.name,
    mainHtml,
    `/people/${encodeURIComponent(person.slug)}`,
    siteUrl,
    inlineCss,
  );
  return htmlOkResponse(request, html);
}
