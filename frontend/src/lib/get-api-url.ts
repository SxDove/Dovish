/**
 * 返回后端 API 基础 URL。
 *
 * 客户端：根据访问域名自动判断
 *   - 通过 cpolar 公网访问 → 使用后端公网地址
 *   - 本地访问 → 使用 localhost:8000
 *   - 其他非本地网络 → 使用后端公网地址
 *
 * 服务端（SSR/API routes）：始终使用 localhost:8000（后端在本地运行）
 */
export function getApiUrl(): string {
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    // 通过 cpolar 公网访问 → 后端公网地址
    if (host.includes("cpolar.top")) {
      return "http://2e2424d6.r7.cpolar.top";
    }
    // 非本地网络 → 也走公网后端
    if (
      host !== "localhost" &&
      host !== "127.0.0.1" &&
      !host.startsWith("192.168.") &&
      !host.startsWith("10.")
    ) {
      return "http://2e2424d6.r7.cpolar.top";
    }
  }
  // 本地访问 / 服务端渲染
  return "http://127.0.0.1:8000";
}
