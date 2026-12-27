import assert from "node:assert/strict";
import test from "node:test";
import { escHtml, etagMatches, minifyCss, safeHref } from "./html.ts";
import { reportErrorHref } from "./report-error.ts";

test("escHtml escapes XSS payloads, quotes, and ampersands", () => {
  assert.equal(
    escHtml(`<script>alert("x" & 'y')</script>`),
    "&lt;script&gt;alert(&quot;x&quot; &amp; &#39;y&#39;)&lt;/script&gt;",
  );
  assert.equal(
    escHtml(`" onmouseover="alert(1)" data-x='`),
    "&quot; onmouseover=&quot;alert(1)&quot; data-x=&#39;",
  );
  assert.equal(escHtml("a&amp;b"), "a&amp;amp;b");
});

test("escHtml preserves Devanagari, Unicode punctuation, and plain ASCII", () => {
  assert.equal(escHtml("खुली सभा · Open Sabha — 18वीं लोकसभा"), "खुली सभा · Open Sabha — 18वीं लोकसभा");
  assert.equal(
    escHtml("The Boilers Bill, 2024 (Amendment) <draft>"),
    "The Boilers Bill, 2024 (Amendment) &lt;draft&gt;",
  );
});

test("safeHref allows http, https, and single-slash relative URLs only", () => {
  assert.equal(safeHref("https://sansad.in/ls/legislation/bills"), "https://sansad.in/ls/legislation/bills");
  assert.equal(safeHref("http://localhost:3000/bills"), "http://localhost:3000/bills");
  assert.equal(safeHref("/bills/rs-liv-2024"), "/bills/rs-liv-2024");
  assert.equal(safeHref("javascript:alert(1)"), "#");
  assert.equal(safeHref("JAVASCRIPT:alert(1)"), "#");
  assert.equal(safeHref("data:text/html,<script>alert(1)</script>"), "#");
  assert.equal(safeHref("//evil.example/phish"), "#");
  assert.equal(safeHref("/\\evil.example/phish"), "#");
  assert.equal(safeHref("not a url"), "#");
});

test("minifyCss strips comments safely and keeps quoted strings and descendant selectors intact", () => {
  const input = `
    /* leading comment */
    .source span::before { content: " · /* not a comment */ "; }
    .rows a:hover .row-title { text-decoration: underline; }
    .card :first-child { margin: 0; }
  `;
  const out = minifyCss(input);
  assert.ok(!out.includes("leading comment"));
  assert.ok(out.includes(`content:" · /* not a comment */ "`));
  assert.ok(out.includes(".rows a:hover .row-title{text-decoration:underline}"));
  assert.ok(out.includes(".card :first-child{margin:0}"));
  assert.throws(() => minifyCss("a{content:'</style>'}"));
});

test("etagMatches handles exact, weak, comma-separated, and wildcard If-None-Match", () => {
  const tag = '"0123456789abcdef0123456789abcdef"';
  assert.equal(etagMatches(null, tag), false);
  assert.equal(etagMatches(tag, tag), true);
  assert.equal(etagMatches(`W/${tag}`, tag), true);
  assert.equal(etagMatches(`"other", ${tag}, "third"`, tag), true);
  assert.equal(etagMatches(`"other", W/${tag}`, tag), true);
  assert.equal(etagMatches("*", tag), true);
  assert.equal(etagMatches('"other"', tag), false);
});

test("reportErrorHref matches ReportErrorLink URL format", () => {
  const href = reportErrorHref(
    "http://localhost:3100",
    "/bills",
    "Error on {url}",
    "Page: {url}\n\nWhat is wrong?\n\n",
  );
  const parsed = new URL(href);
  assert.equal(parsed.origin + parsed.pathname, "https://github.com/ark4u/DOGE/issues/new");
  assert.equal(parsed.searchParams.get("title"), "Error on http://localhost:3100/bills");
  assert.equal(parsed.searchParams.get("body"), "Page: http://localhost:3100/bills\n\nWhat is wrong?\n\n");
});
