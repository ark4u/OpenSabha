// Liveness check for the web container: answers without calling the read API or rendering a page.
export function GET() {
  return Response.json({ status: "ok" }, { headers: { "Cache-Control": "no-store" } });
}
