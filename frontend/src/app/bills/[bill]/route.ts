// A Bill's page: pure-HTML Route Handler (zero client JS, inline CSS, strong ETag / 304).
// Renders its number, kind, status and Ministry; the Minister in charge of a Government Bill
// or the Member in charge of a Private Member's Bill, linked when their name matches one
// Person; its stages in both Houses, each with its own date; and links to its official texts
// on sansad.in, which Open Sabha does not copy (ADR 0004).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { type Bill, type InCharge, type Source, findBill } from "@/lib/api";
import { billNumber, billStatus, stageDate, stageTitle } from "@/lib/bills";
import { formatIstTime } from "@/lib/dates";
import { escHtml, etagMatches, minifyCss, safeHref } from "@/lib/html";
import { format, getMessages } from "@/lib/messages";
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

/** "Assented · Act 23 of 2026" */
function statusLabel(bill: Bill): string {
  const status = billStatus(bill);
  if (!bill.act) return status;
  const act =
    bill.act.year === null
      ? format(m.bill.actNoYear, { number: bill.act.number })
      : format(m.bill.act, { number: bill.act.number, year: bill.act.year });
  return `${status} · ${act}`;
}

/** The Minister or Member in charge, linked to their page when the name matched one Person,
 * with the name as the source gives it and where it comes from: the Bill's text as
 * introduced, for a Minister, or the Bills list, for a Member. */
function renderInCharge(bill: Bill, inCharge: InCharge): string {
  const government = bill.kind === "government";
  const { person } = inCharge;
  const rawHref =
    person &&
    (!government && inCharge.member_slug
      ? `/members/${encodeURIComponent(inCharge.member_slug)}`
      : `/people/${encodeURIComponent(person.slug)}`);
  const who =
    person && rawHref
      ? `<a href="${escHtml(safeHref(rawHref))}">${escHtml(person.name)}</a>`
      : government
        ? ""
        : escHtml(inCharge.as_given);
  const asPrinted = government
    ? `<span class="note">${escHtml(format(m.bill.asPrinted, { line: inCharge.as_given }))}</span>`
    : "";
  const sourceNote = renderSourceNote(
    inCharge.source,
    government ? m.source.billTextFetchedAt : m.source.billsFetchedAt,
  );
  return who + asPrinted + sourceNote;
}

function renderBillDocument(bill: Bill, siteUrl: string): string {
  const government = bill.kind === "government";
  const categoryRow = bill.category
    ? `<dt>${escHtml(m.bill.category)}</dt><dd>${escHtml(bill.category)}</dd>`
    : "";
  const ministryRow =
    bill.ministry || bill.ministry_as_given
      ? `<dt>${escHtml(m.bill.ministry)}</dt><dd>${
          bill.ministry
            ? `<a href="${escHtml(safeHref(`/ministries/${encodeURIComponent(bill.ministry.slug)}`))}">${escHtml(bill.ministry.name)}</a>`
            : escHtml(bill.ministry_as_given ?? "")
        }</dd>`
      : "";
  const inChargeValue = bill.in_charge
    ? renderInCharge(bill, bill.in_charge)
    : escHtml(m.bill.noMinister);

  const stagesHtml = bill.stages
    .map((stage, i) => {
      const cls = stage.date === null ? ' class="undated"' : "";
      return `<li${cls}><span class="lead">${escHtml(stageTitle(stage))}</span><small>${escHtml(stageDate(bill.stages, i))}</small></li>`;
    })
    .join("");

  const documentsHtml =
    bill.documents.length > 0
      ? `<h2 class="section-title">${escHtml(m.bill.texts)}</h2><ul class="list">` +
        bill.documents
          .map(
            (doc) =>
              `<li><a href="${escHtml(safeHref(doc.url))}">${escHtml(format(m.bill.document, { label: m.bill.documents[doc.kind] }))}</a></li>`,
          )
          .join("") +
        `</ul>`
      : "";

  const mainHtml =
    `<p class="back"><a href="/bills">${escHtml(m.bill.back)}</a></p>` +
    `<h1 class="title">${escHtml(bill.title)}</h1>` +
    `<p class="sub">${escHtml(billNumber(bill))} · ${escHtml(m.bill.kinds[bill.kind])}</p>` +
    `<dl class="facts">` +
    `<dt>${escHtml(m.bill.status)}</dt><dd>${escHtml(statusLabel(bill))}</dd>` +
    categoryRow +
    ministryRow +
    `<dt>${escHtml(government ? m.bill.minister : m.bill.member)}</dt><dd>${inChargeValue}</dd>` +
    `</dl>` +
    `<h2 class="section-title">${escHtml(m.bill.stages)}</h2>` +
    `<ol class="list stages">${stagesHtml}</ol>` +
    documentsHtml +
    renderSourceNote(bill.source, m.source.billsFetchedAt);

  return renderDocument(bill.title, mainHtml, `/bills/${encodeURIComponent(bill.slug)}`, siteUrl);
}

export async function GET(
  request: Request,
  context: { params: Promise<{ bill: string }> },
): Promise<Response> {
  const { bill: slug } = await context.params;
  const bill = await findBill(slug);
  const siteUrl = process.env.SITE_URL ?? "http://localhost:3000";

  if (!bill) {
    const body = Buffer.from(
      renderNotFound(`/bills/${encodeURIComponent(slug)}`, siteUrl),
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

  const body = Buffer.from(renderBillDocument(bill, siteUrl), "utf8");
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
