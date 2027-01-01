import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Dovish - 量化分析系统",
  description: "基于 CANSLIM 选股与技术分析的 A 股量化平台",
};

const navItems = [
  { href: "/market", label: "大盘" },
  { href: "/trend-analysis", label: "趋势" },
  { href: "/sectors", label: "板块" },
  { href: "/smallcap", label: "小市值" },
  { href: "/technical", label: "技术" },
  { href: "/news", label: "新闻" },
  { href: "/agent", label: "Agent" },
  { href: "/database", label: "数据库" },
  { href: "/backtest", label: "回测" },
  { href: "/monitor", label: "监控" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" className="h-full antialiased" suppressHydrationWarning>
      <body className="h-full flex flex-col bg-background text-foreground">
        <nav className="shrink-0 border-b border-border bg-white/80 backdrop-blur-sm">
          <div className="mx-auto flex max-w-7xl items-center gap-1 px-6 py-2.5">
            <Link href="/" className="flex items-center gap-2 mr-6">
              <span className="text-lg">🕊️</span>
              <span className="text-sm font-bold">Dovish</span>
            </Link>
            {navItems.map((item) => (
              <Link key={item.href} href={item.href}
                className="rounded-lg px-3 py-1.5 text-sm text-accent-light transition-colors hover:bg-surface-hover hover:text-foreground"
              >
                {item.label}
              </Link>
            ))}
          </div>
        </nav>
        <main className="flex-1 overflow-auto">
          <div className="mx-auto max-w-7xl px-6 py-4">{children}</div>
        </main>
      </body>
    </html>
  );
}
