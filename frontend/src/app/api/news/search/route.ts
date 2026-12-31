import { NextRequest, NextResponse } from "next/server";
import { getApiUrl } from "@/lib/get-api-url";

// 服务端路由，后端在本地运行
const API_BASE = getApiUrl();

export async function GET(req: NextRequest) {
  const { searchParams } = new URL(req.url);
  const stockCode = searchParams.get("stock_code");
  const stockName = searchParams.get("stock_name") || "";
  const limit = searchParams.get("limit") || "10";

  if (!stockCode) {
    return NextResponse.json({ error: "缺少 stock_code 参数" }, { status: 400 });
  }

  try {
    const res = await fetch(
      `${API_BASE}/api/news/search?stock_code=${stockCode}&stock_name=${encodeURIComponent(stockName)}&limit=${limit}`,
      { signal: AbortSignal.timeout(15000) }
    );

    if (!res.ok) {
      const errText = await res.text();
      console.error("后端新闻接口错误:", res.status, errText);
      return NextResponse.json({ error: "新闻接口请求失败" }, { status: 502 });
    }

    const data = await res.json();
    return NextResponse.json(data);
  } catch (err: any) {
    console.error("调用后端新闻接口失败:", err?.message);
    return NextResponse.json({ error: "后端服务未响应，请确认 backend 已启动 (port 8000)" }, { status: 503 });
  }
}
