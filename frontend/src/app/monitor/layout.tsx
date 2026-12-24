import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "系统监控台 · Dovish",
  description: "查看 Dovish 前端页面、FastAPI 接口与关键数据链路的实时通断状态",
};

export default function MonitorLayout({ children }: { children: React.ReactNode }) {
  return children;
}
