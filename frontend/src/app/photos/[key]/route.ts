// Our own copy of a Person's official photo (ADR 0004), passed on from the read API,
// which the browser cannot reach. The key is a Person's address ("4022-d-purandeswari",
// "rs-2288-nirmala-sitharaman") or the number it begins with.
import { API_TIMEOUT_MS, apiUrl } from "@/lib/api";

export async function GET(request: Request, ctx: RouteContext<"/photos/[key]">) {
  const { key } = await ctx.params;
  if (!/^(rs-)?\d+(-[a-z0-9-]+)?$/.test(key)) {
    return new Response(null, { status: 404 });
  }
  const known = request.headers.get("if-none-match");
  const photo = await fetch(`${apiUrl()}/people/${key}/photo`, {
    headers: known ? { "If-None-Match": known } : {},
    signal: AbortSignal.timeout(API_TIMEOUT_MS),
  });
  // Read whole, whatever the answer: the time limit then covers the read API and not a slow
  // phone's download, and the connection stays open for the next request.
  const content = await photo.arrayBuffer();
  const headers = new Headers({ "Cache-Control": "public, max-age=86400" });
  const etag = photo.headers.get("etag");
  if (etag) headers.set("ETag", etag);
  if (photo.status === 304) {
    return new Response(null, { status: 304, headers });
  }
  if (!photo.ok) {
    return new Response(null, { status: photo.status === 404 ? 404 : 502 });
  }
  headers.set("Content-Type", photo.headers.get("content-type") ?? "application/octet-stream");
  return new Response(content, { headers });
}
