import { getApiUrl } from "@/lib/get-api-url";

type QueryValue = string | number | boolean | null | undefined;

/** Central JSON client. Pages call typed API helpers instead of building URLs. */
export async function getJson<T>(
  path: string,
  params: Record<string, QueryValue> = {},
  init?: RequestInit,
): Promise<T> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null) query.set(key, String(value));
  }
  const queryString = query.toString();
  const suffix = queryString ? `?${queryString}` : "";
  const response = await fetch(`${getApiUrl()}${path}${suffix}`, {
    cache: "no-store",
    ...init,
  });
  if (!response.ok) throw new Error(`请求失败: ${response.status}`);
  return response.json() as Promise<T>;
}
