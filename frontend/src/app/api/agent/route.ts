import { getApiUrl } from "@/lib/get-api-url";

/** Compatibility proxy: the formal Agent runtime lives in FastAPI. */
export async function POST(req: Request) {
  try {
    const body = await req.json();
    const content = typeof body.content === "string"
      ? body.content
      : [...(Array.isArray(body.messages) ? body.messages : [])].reverse().find((item: { role?: string }) => item.role === "user")?.content;
    if (!content) return Response.json({ error: "content 不能为空" }, { status: 400 });
    const response = await fetch(getApiUrl() + "/api/v1/agent/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: body.session_id ?? null, content }),
      cache: "no-store",
    });
    return new Response(await response.text(), { status: response.status, headers: { "Content-Type": "application/json; charset=utf-8" } });
  } catch (error) {
    return Response.json({ error: error instanceof Error ? error.message : "Agent proxy failed" }, { status: 502 });
  }
}
