"use client";

import { useState, useEffect } from "react";
import { getApiUrl } from "@/lib/get-api-url";
const API = getApiUrl();

interface NewsItem {
  title: string;
  time: string;
  source: string;
  url: string;
  content: string;
  category: string;
}

const CATEGORY_OPTIONS = [
  { label: "全部", value: "" },
  { label: "全球", value: "全球" },
  { label: "股票", value: "股票" },
  { label: "基金", value: "基金" },
  { label: "期货", value: "期货" },
];

export default function NewsPage() {
  const [news, setNews] = useState<NewsItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [category, setCategory] = useState("");
  const [error, setError] = useState("");

  const fetchNews = async (cat: string) => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ limit: "50" });
      if (cat) params.set("category", cat);
      const res = await fetch(`${API}/api/global-news?${params}`);
      const data = await res.json();
      if (data.error) {
        setError(data.error);
      } else {
        setNews(data.news || []);
      }
    } catch (e: any) {
      setError(e.message || "请求失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchNews(category);
    // 每60秒自动刷新
    const timer = setInterval(() => fetchNews(category), 60000);
    return () => clearInterval(timer);
  }, [category]);

  return (
    <div className="space-y-4">
      {/* 标题 */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold">📰 全球资讯</h1>
          <p className="text-sm text-accent-light mt-1">东财 7×24 快讯 · 每分钟自动刷新</p>
        </div>
        <button
          onClick={() => fetchNews(category)}
          disabled={loading}
          className="px-3 py-1.5 text-xs border border-border rounded-lg hover:bg-surface-hover disabled:opacity-50"
        >
          {loading ? "加载中..." : "🔄 刷新"}
        </button>
      </div>

      {/* 分类过滤 */}
      <div className="flex flex-wrap gap-2">
        {CATEGORY_OPTIONS.map((opt) => (
          <button
            key={opt.value}
            onClick={() => setCategory(opt.value)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors
              ${category === opt.value
                ? "bg-blue-600 text-white"
                : "bg-surface border border-border text-accent-light hover:border-blue-300"
              }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {/* 错误提示 */}
      {error && (
        <div className="rounded-xl border border-red-300 bg-red-50 p-3 text-sm text-red-800">
          ⚠️ {error}
        </div>
      )}

      {/* 新闻列表 */}
      <div className="rounded-xl border border-border bg-surface overflow-hidden">
        {loading && news.length === 0 ? (
          <div className="text-center py-16 text-accent-light text-sm">
            <div className="animate-spin inline-block w-6 h-6 border-2 border-blue-600 border-t-transparent rounded-full mb-2"></div>
            <p>加载中...</p>
          </div>
        ) : news.length === 0 ? (
          <div className="text-center py-16 text-accent-light text-sm">
            <p className="text-2xl mb-2">📭</p>
            <p>暂无快讯数据</p>
          </div>
        ) : (
          <div className="divide-y divide-border/60">
            {news.map((item, i) => (
              <div key={i} className="px-4 py-3 hover:bg-surface-hover transition-colors">
                <div className="flex items-start gap-3">
                  {/* 时间 */}
                  <div className="flex-shrink-0 w-16 text-right">
                    <span className="text-xs text-accent-light/60 font-mono">
                      {item.time ? item.time.slice(11, 16) : ""}
                    </span>
                  </div>
                  
                  {/* 内容 */}
                  <div className="flex-1 min-w-0">
                    {item.url ? (
                      <a
                        href={item.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-foreground font-medium text-sm hover:text-blue-600 transition-colors block mb-1 leading-relaxed"
                      >
                        {item.title}
                      </a>
                    ) : (
                      <p className="text-foreground font-medium text-sm mb-1 leading-relaxed">
                        {item.title}
                      </p>
                    )}
                    {item.content && (
                      <p className="text-xs text-accent-light mb-1.5 line-clamp-2 leading-relaxed">
                        {item.content}
                      </p>
                    )}
                    <div className="flex items-center gap-2 text-xs">
                      <span className="px-1.5 py-0.5 rounded font-medium bg-blue-100 text-blue-700">
                        {item.source || "东财"}
                      </span>
                      {item.category && (
                        <span className="px-1.5 py-0.5 rounded font-medium bg-gray-100 text-gray-600">
                          {item.category}
                        </span>
                      )}
                      <span className="text-accent-light/60">{item.time}</span>
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 底部统计 */}
      <div className="text-xs text-accent-light/50 text-center py-1">
        {news.length > 0 ? `共 ${news.length} 条快讯` : ""}
      </div>
    </div>
  );
}
