// Ministries: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Every Ministry of the Union government, and every department that answers to no ministry,
// with the Ministers who answer for it today.
import { type MinistryHolder, getMinistries } from "@/lib/api";
import { escHtml } from "@/lib/html";
import { getMessages, list } from "@/lib/messages";
import { officeTitle } from "@/lib/offices";
import { htmlResponse, renderDocument, renderSourceNote } from "./render";

const m = getMessages();

// content-visibility skips layout/paint for offscreen rows.
const extraCss = ".rows>li{content-visibility:auto;contain-intrinsic-block-size:auto 72px}";

/** "Rajnath Singh (Cabinet Minister) and Sanjay Seth (Minister of State)" */
function ministersLabel(ministers: MinistryHolder[]): string {
  if (ministers.length === 0) return m.ministries.nobody;
  return list(
    ministers.map(
      (minister) => `${minister.person.name} (${officeTitle({ kind: "minister", level: minister.level })})`,
    ),
  );
}

export async function GET(request: Request): Promise<Response> {
  const { ministries, source } = await getMinistries();
  const url = new URL(request.url);

  let bodyContent: string;
  if (source) {
    let items = "";
    for (const ministry of ministries) {
      const href = escHtml(`/ministries/${encodeURIComponent(ministry.slug)}`);
      items +=
        `<li><a href="${href}">` +
        `<span class="row-title">${escHtml(ministry.name)}</span>` +
        `<span class="row-sub">${escHtml(ministersLabel(ministry.ministers))}</span>` +
        `</a></li>`;
    }
    bodyContent = `<ul class="rows">${items}</ul>${renderSourceNote(source, m.source.councilFetchedAt)}`;
  } else {
    bodyContent = `<p class="sub">${escHtml(m.ministries.notLoaded)}</p>`;
  }

  const main =
    `<h1 class="title">${escHtml(m.ministries.title)}</h1>` +
    `<p class="sub">${escHtml(m.ministries.intro)}</p>` +
    bodyContent;

  const html = renderDocument({
    title: m.ministries.title,
    main,
    reportPath: `/ministries${url.search}`,
    extraCss,
  });

  return htmlResponse(request, html);
}
