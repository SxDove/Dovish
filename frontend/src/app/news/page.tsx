"use client";

import { useState, useEffect } from "react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

interface NewsItem {
  title: string; content: string; publish_time: string;
  source: string; url: string;
}

interface CanslimStock {
  code: string; name: string;
}

const SOURCE_COLORS: Record<string, string> = {
  "财联社": "bg-cyan-100 text-cyan-700",
  "证券时报": "bg-blue-100 text-blue-700",
  "每日经济新闻": "bg-rose-100 text-rose-700",
  "第一财经": "bg-purple-100 text-purple-700",
};

export default function NewsPage() {
  const [code, setCode] = useState("");
  const [news, setNews] = useState<NewsItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [input, setInput] = useState("");
  const [canslimStocks, setCanslimStocks] = useState<CanslimStock[]>([]);

  const fetchNews = async (c: string) => {
    setLoading(true);
    try {
      const res = await fetch(`${API}/api/news/search?stock_code=${c}&limit=10`);
      const data = await res.json();
      setNews(data.results || []);
    } catch {} finally { setLoading(false); }
  };

  useEffect(() => {
    fetch(`${API}/api/canslim/screen`).then(r => r.json()).then(d => {
      const stocks = (d.stocks || []).map((s: any) => ({ code: s.code, name: s.name }));
      setCanslimStocks(stocks);
      if (stocks.length > 0) {
        setCode(stocks[0].code);
        setInput(stocks[0].code);
        fetchNews(stocks[0].code);
      }
    }).catch(() => {});
  }, []);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">新闻面</h1>
          <p className="text-sm text-accent-light mt-1">CANSLIM 选股 · 个股新闻</p>
        </div>
        <div className="flex items-center gap-2">
          <input value={input} onChange={e => setInput(e.target.value)}
            onKeyDown={e => e.key === "Enter" && code && (setCode(input), fetchNews(input))}
            placeholder="股票代码" className="rounded-lg border border-border bg-surface px-3 py-1.5 text-sm w-28 outline-none" />
          <button onClick={() => code && (setCode(input), fetchNews(input))}
            disabled={loading}
            className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm text-white hover:bg-blue-700 disabled:opacity-50">
            {loading ? "..." : "搜索"}
          </button>
        </div>
      </div>

      {canslimStocks.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {canslimStocks.map(s => (
            <button key={s.code} onClick={() => (setCode(s.code), setInput(s.code), fetchNews(s.code))}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-colors whitespace-nowrap
                ${code === s.code ? "bg-blue-600 text-white" : "bg-surface border border-border text-accent-light hover:border-blue-300"}`}>
              {s.name}
            </button>
          ))}
        </div>
      )}

      <div className="rounded-xl border border-border bg-surface overflow-hidden">
        {loading ? (
          <div className="text-center py-16 text-accent-light text-sm">加载中...</div>
        ) : news.length === 0 ? (
          <div className="text-center py-16 text-accent-light text-sm">
            <p className="text-2xl mb-2">📭</p>
            <p>暂无新闻数据</p>
          </div>
        ) : (
          <div className="divide-y divide-border/60">
            {news.map((item, i) => (
              <div key={i} className="px-4 py-3 hover:bg-surface-hover transition-colors">
                <a href={item.url} target="_blank" rel="noopener noreferrer"
                  className="text-foreground font-medium text-sm hover:text-blue-600 transition-colors block mb-1 leading-relaxed">
                  {item.title}
                </a>
                {item.content && (
                  <p className="text-xs text-accent-light mb-1.5 line-clamp-2 leading-relaxed">{item.content}</p>
                )}
                <div className="flex items-center gap-2 text-xs">
                  <span className={`px-1.5 py-0.5 rounded font-medium ${SOURCE_COLORS[item.source] || "bg-gray-100 text-gray-600"}`}>
                    {item.source || "未知"}
                  </span>
                  <span className="text-accent-light/60">{item.publish_time}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="text-xs text-accent-light/50 text-center py-1">
        {news.length > 0 ? `共 ${news.length} 条 · ${code}` : canslimStocks.length > 0 ? `加载中，请选择股票` : ""}
      </div>
    </div>
  );
}
