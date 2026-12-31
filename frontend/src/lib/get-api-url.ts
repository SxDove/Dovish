/**
 * 返回后端 API 基础 URL。
 *
 * 本地浏览器统一访问 localhost:8000（优先解析到 IPv6 回环）；
 * 公网部署通过 NEXT_PUBLIC_API_BASE
 * 指定 HTTPS API 域名，不再把临时 cpolar 地址写死在源码中。
 */
const configuredApiBase = (process.env.NEXT_PUBLIC_API_BASE || "").trim().replace(/\/+$/, "");

export function getApiUrl(): string {
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    const isLocal =
      host === "localhost" ||
      host === "127.0.0.1" ||
      host.startsWith("192.168.") ||
      host.startsWith("10.");
    if (isLocal) return "http://localhost:8000";
    return configuredApiBase;
  }
  return configuredApiBase || "http://[::1]:8000";
}
