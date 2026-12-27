// Find your MP: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Search by an MP's name or a Constituency's name via a plain GET form, or browse by state.
import { type ConstituencyWithMember, type Search, type States, getStates, search } from "@/lib/api";
import { escHtml } from "@/lib/html";
import {
  getInlineCss,
  htmlOkResponse,
  renderDocument,
  renderFormatted,
  renderSourceNote,
} from "@/lib/member-html";
import { format, getMessages, plural } from "@/lib/messages";

const m = getMessages();
const inlineCss = getInlineCss();

function constituencyCount(total: number, vacant: number): string {
  const constituencies = plural(m.constituency.count, total);
  return vacant ? format(m.constituency.withVacant, { constituencies, vacant }) : constituencies;
}

function renderConstituencyList(constituencies: ConstituencyWithMember[]): string {
  const items = constituencies
    .map((c) => {
      const pageHref = escHtml(`/constituencies/${encodeURIComponent(c.slug)}`);
      if (!c.member) {
        return (
          `<li>` +
          `<a class="lead" href="${pageHref}">${escHtml(`${c.name}, ${c.state}`)}</a>` +
          `<small class="vacant">${escHtml(m.constituency.vacant)}</small>` +
          `</li>`
        );
      }
      const memberLink = `<a href="${escHtml(`/members/${encodeURIComponent(c.member.slug)}`)}">${escHtml(c.member.name)}</a>`;
      const constituencyLink = `<a href="${pageHref}">${escHtml(c.name)}</a>`;
      const mpFor = renderFormatted(m.constituency.mpFor, {
        constituency: constituencyLink,
        state: escHtml(c.state),
      });
      const sub = renderFormatted(m.constituency.withParty, {
        who: mpFor,
        party: escHtml(c.member.party.name),
      });
      return `<li><span class="lead">${memberLink}</span><small>${sub}</small></li>`;
    })
    .join("");
  return `<ul class="list constituencies">${items}</ul>`;
}

function renderMembersMain(query: string, found: Search | null, states: States): string {
  if (!states.sources) {
    return (
      `<h1 class="title">${escHtml(m.find.title)}</h1>` +
      `<p class="sub">${escHtml(m.find.notLoaded)}</p>`
    );
  }

  const form =
    `<form class="search" action="/members" method="get" role="search">` +
    `<label for="q">${escHtml(m.find.label)}</label>` +
    `<div>` +
    `<input id="q" name="q" type="search" value="${escHtml(query)}" autocomplete="off" enterkeyhint="search">` +
    `<button type="submit">${escHtml(m.find.button)}</button>` +
    `</div>` +
    `</form>`;

  let results = "";
  if (found) {
    if (found.results.length === 0) {
      results = `<section aria-live="polite"><p class="sub">${escHtml(format(m.find.none, { query }))}</p></section>`;
    } else {
      const headingText = found.near_spellings
        ? format(m.find.near, { query })
        : plural(m.find.found, found.results.length, { query });
      results =
        `<section aria-live="polite">` +
        `<p class="sub">${escHtml(headingText)}</p>` +
        renderConstituencyList(found.results) +
        `</section>`;
    }
  }

  const stateItems = states.states
    .map(
      (state) =>
        `<li>` +
        `<a href="${escHtml(`/states/${encodeURIComponent(state.slug)}`)}">${escHtml(state.name)}</a>` +
        `<small>${escHtml(constituencyCount(state.constituencies, state.vacant))}</small>` +
        `</li>`,
    )
    .join("");

  const sources =
    renderSourceNote(states.sources.members, m.source.membersFetchedAt) +
    (states.sources.vacant_constituencies
      ? renderSourceNote(states.sources.vacant_constituencies, m.source.vacanciesFetchedAt)
      : "");

  return (
    `<h1 class="title">${escHtml(m.find.title)}</h1>` +
    form +
    results +
    `<h2 id="states" class="section-title">${escHtml(m.find.browse)}</h2>` +
    `<ul class="list states">${stateItems}</ul>` +
    sources
  );
}

export async function GET(request: Request): Promise<Response> {
  const url = new URL(request.url);
  const query = (url.searchParams.get("q") ?? "").trim();
  const [found, states] = await Promise.all([query ? search(query) : null, getStates()]);
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";
  const reportPath = query ? `/members?${new URLSearchParams({ q: query }).toString()}` : "/members";
  const mainHtml = renderMembersMain(query, found, states);
  const html = renderDocument(m.find.title, mainHtml, reportPath, siteUrl, inlineCss);
  return htmlOkResponse(request, html);
}
