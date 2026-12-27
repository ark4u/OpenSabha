// Safe HTML escaping, URL checking, and lightweight CSS minification for pure-HTML Route Handlers.

const ESC_MAP: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

/** Escapes text for safe interpolation into HTML element text or quoted attributes. */
export function escHtml(value: string): string {
  return value.replace(/[&<>"']/g, (ch) => ESC_MAP[ch]);
}

/** Allows only http:, https:, or same-origin relative paths (starting with a single "/"). */
export function safeHref(url: string): string {
  if (url.startsWith("/") && !url.startsWith("//") && !url.startsWith("/\\")) {
    return url;
  }
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return url;
    }
  } catch {
    // Invalid URL falls through to "#".
  }
  return "#";
}

/** Strips CSS comments and redundant whitespace outside quoted strings for inline <style>.
 * Preserves spaces inside selectors (e.g. `.foo :hover`) so semantics never change. */
export function minifyCss(css: string): string {
  if (/<\/style/i.test(css)) {
    throw new Error("Stylesheet must not contain a closing </style tag");
  }
  let out = "";
  let i = 0;
  let depth = 0;
  let quote: string | null = null;
  let pendingSpace = false;
  const trimPrev = (ch: string) =>
    ch === "{" || ch === "}" || ch === ";" || (depth > 0 && (ch === ":" || ch === ","));
  while (i < css.length) {
    const ch = css[i];
    if (quote) {
      out += ch;
      if (ch === "\\" && i + 1 < css.length) {
        out += css[i + 1];
        i += 2;
        continue;
      }
      if (ch === quote) quote = null;
      i++;
      continue;
    }
    if (ch === '"' || ch === "'") {
      if (pendingSpace) {
        out += " ";
        pendingSpace = false;
      }
      quote = ch;
      out += ch;
      i++;
      continue;
    }
    if (ch === "/" && css[i + 1] === "*") {
      const end = css.indexOf("*/", i + 2);
      i = end === -1 ? css.length : end + 2;
      continue;
    }
    if (/\s/.test(ch)) {
      pendingSpace = out.length > 0 && !trimPrev(out[out.length - 1]);
      i++;
      continue;
    }
    if (pendingSpace && !trimPrev(ch)) {
      out += " ";
    }
    pendingSpace = false;
    if (ch === "{") depth++;
    else if (ch === "}") {
      depth = Math.max(0, depth - 1);
      if (out.endsWith(";")) out = out.slice(0, -1);
    }
    out += ch;
    i++;
  }
  return out.trim();
}

/** RFC 9110 weak comparison for GET If-None-Match headers (supports "*", lists, and W/ tags). */
export function etagMatches(ifNoneMatch: string | null, etag: string): boolean {
  if (!ifNoneMatch) return false;
  const target = etag.replace(/^W\//, "");
  return ifNoneMatch.split(",").some((part) => {
    const token = part.trim();
    return token === "*" || token.replace(/^W\//, "") === target;
  });
}
