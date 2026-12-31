import OpenAI from "openai";
import { getApiUrl } from "@/lib/get-api-url";

// Agent 模型网关：服务端路由，后端在本地运行
const API = getApiUrl();

const client = new OpenAI({
  apiKey: process.env.DEEPSEEK_API_KEY,
  baseURL: process.env.DEEPSEEK_BASE_URL,
});

const SYSTEM_PROMPT = `你是 Dovish 的 A 股量化投研 Agent。你非常了解中国A股市场和技术分析。

## 报告输出格式（重要）

当用户询问某只股票的分析时，严格按照以下模板输出。

### 报告模板

> **{股票名称}（{代码}）· {日期}**　价格={xx}　涨跌={±xx%}

#### 一、CANSLIM 基本面评分
| 维度 | 结果 | 数值（门槛） |
| :--- | :---: | :--- |
| **C** 盈利增速 | ✅/❌ | **xx%**（≥25%） |
| **A** 长期价值 | ✅/❌ | ROE=**xx%**（≥17%），可得年度CAGR=**xx%**（≥25%） |
| **N** 形态突破 | ✅/❌ | 距52周高=**xx%**（≥85%） |
| **S** 市值适中 | ✅/❌ | **xx亿**（50~500亿） |
| **L** 相对强度 | ✅/❌ | RPS=**xx**（≥80） |
| **I** 机构关注 | ✅/❌ | 换手率=**xx%**（2%~15%） |
| **G** 板块强度 | ✅/❌ | 行业=xx |
| **M** 大势 | ✅/❌ | 全指等权 932535.CSI vs MA10 |
| **总分** | **X/8** | **优秀/良好/一般** |

> 析：达标项用数据说话，不达标项点明差多少及影响。

#### 二、板块定位
> 同行业CANSLIM入选股按评分排序，点明该股在板块中的相对位置。

#### 三、综合研判
**优势**：…　**短板**：…　**风险**：…　**参考思路**：…

## 格式规则
- 表格统一**3列**，不超3列。表头用 「:---」「:---:」「:---」 对齐
- 关键数字**加粗**（评分、百分比、RPS、ADX、AMPE、决策动作）
- 每节之间空一行。不要多余空行
- **不写"你好""以下是""希望对你有帮助"** 等废话
- **不写"推测""预计""可能"**——有数据写数据，没数据不写
- 只有综合研判可以有一句主观判断

## CANSLIM 评分标准
- C: 最新单季归母净利润相对上一季报的环比增速 ≥ 25%
- A: ROE ≥ 17% 且可得年度归母净利润 CAGR ≥ 25%（通常 3 个年报点、2 个增长区间）
- N: 股价接近52周新高(≥85%)
- S: 流通市值 50~500亿（亮灯条件，筛选范围 50亿~3000亿）
- L: RPS ≥ 80
- I: 换手率 2%~15%
- G: 行业在5/10/20日板块涨幅前6
- M: 全指等权 932535.CSI > MA10

## CANSLIM 全量过滤流程（技术页后台运行）
系统每天全市场扫描一次，过滤链条如下：

① 基础过滤：剔除 ST / 退市 / 科创板(68开头) / 创业板(30开头) / 停牌
② 股价 ≥ 5 元（CANSLIM极少低于5元）
③ 上市 ≥ 1 年（不足250日无法算RPS）
④ 成交额 ≥ 4 亿（排除流动性不足）
⑤ 市值范围：**50亿 ~ 3000亿**（筛选入围），S维度亮灯条件为 **50亿 ~ 500亿**
⑥ RPS 计算：IBD 三窗口加权（**250d×63% + 125d×21% + 50d×16%**），全市场排名
⑦ RPS 过滤：每个行业内只保留 RPS 前 **50%** 的股票
⑧ G 板块过滤：只保留行业在板块涨幅 **前30** 的股票
⑨ 财务门控：ROE、最新单季归母净利润环比增速、可得年度归母净利润 CAGR 任一为负 → 剔除
⑩ 8维度逐只打分，按总分降序排列
⑪ 展示 Top 20

统计卡片含义：
- **覆盖范围**：通过 ①~⑤ 硬性条件后的候选池大小
- **RPS 基数**：全市场排名基准数
- **通过筛选**：score ≥ 3 的股票数
- **高分股票**：score ≥ 5 的股票数
- **最终展示**：Top N 展示只数

## 注意事项
- 行情与财务数据来自项目云端 PostgreSQL（由 Tushare 同步），财务数据有延迟
- RPS 基于 250/125/50 日三窗口加权
- 不构成投资建议`;

/** 粗略估算 token 数 */
function estimateTokens(text: string): number {
  let chinese = 0, english = 0;
  for (const ch of text) {
    if (/[一-鿿㐀-䶿]/.test(ch)) chinese++;
    else if (/[a-zA-Z0-9]/.test(ch)) english++;
  }
  return chinese * 2 + Math.ceil(english / 4);
}

/** 截断消息历史 */
function truncateMessages(messages: any[], maxTokens = 28000): any[] {
  let total = 0;
  const sliced: any[] = [];
  for (let i = messages.length - 1; i >= 0; i--) {
    const msg = messages[i];
    const tokens = estimateTokens(msg.content || "");
    if (total + tokens > maxTokens) break;
    total += tokens;
    sliced.unshift(msg);
  }
  return sliced;
}

/** 带超时的 fetch */
async function fetchWithTimeout(url: string, ms: number): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), ms);
  try {
    const res = await fetch(url, { signal: controller.signal });
    return res;
  } finally {
    clearTimeout(timer);
  }
}

interface CanslimDetail {
  pass?: boolean;
  value?: string | number;
  roe?: string | number;
  avg_growth_5yr?: string | number;
  near_high_ratio?: number;
  gain_from_low?: number;
}

interface CanslimStock {
  code: string;
  name: string;
  score: number;
  price?: number | null;
  change_pct?: number | null;
  industry?: string;
  details: Record<string, CanslimDetail> & { RPS?: number };
}

interface CanslimScreen {
  stocks?: CanslimStock[];
  meta?: {
    sector_rankings?: Record<string, { d5: number; d10: number; d20: number; avg: number }>;
    market_trend?: { index_name?: string; state?: string; current?: number; ma10?: number; tip?: string };
  };
}

/** 构建市场上下文：只调用正式 PostgreSQL API。 */
async function buildMarketContext(): Promise<string> {
  try {
    const res = await fetchWithTimeout(`${API}/api/v1/screen/canslim`, 30000);
    if (!res.ok) return "";
    const screen = await res.json() as CanslimScreen;
    const lines: string[] = [];
    const stocks = (screen.stocks || []).slice(0, 10);
    if (stocks.length > 0) {
      lines.push("### CANSLIM Top 10（含详细信息）");
      stocks.forEach((s) => {
        const d = s.details || {};
        const dims = ["C", "A", "N", "S", "L", "I", "G", "M"].map(k => d[k]?.pass ? "✅" : "❌").join("");
        const cVal = d.C?.value ?? "-";
        const aRoe = d.A?.roe ?? "-";
        const aCagr = d.A?.avg_growth_5yr ?? "-";
        const nRatio = d.N?.near_high_ratio != null ? `${(d.N.near_high_ratio * 100).toFixed(0)}%` : "-";
        const gainLow = d.N?.gain_from_low != null ? `${(d.N.gain_from_low * 100).toFixed(1)}%` : "-";
        lines.push(
          `- **${s.name}**(${s.code}) 评分=${s.score}/8 ${dims}` +
          ` | 价格=${s.price ?? "-"} 涨跌=${s.change_pct != null ? `${s.change_pct > 0 ? "+" : ""}${s.change_pct}%` : "-"}` +
          ` | C=${cVal} A(ROE=${aRoe},CAGR=${aCagr}) N(高=${nRatio},低=${gainLow})` +
          ` | RPS=${d.RPS ?? "-"} 市值=${d.S?.value ?? "-"} 换手=${d.I?.value ?? "-"} 行业=${s.industry}`
        );
      });
    }
    const rankings = screen.meta?.sector_rankings || {};
    const top5d = Object.entries(rankings)
      .map(([name, values]) => [name, values.d5] as [string, number])
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3);
    if (top5d.length > 0) {
      lines.push("### 5日板块涨幅 Top 3");
      top5d.forEach(([name, val]) => lines.push(`- ${name}: ${val > 0 ? "+" : ""}${val.toFixed(2)}%`));
    }
    const market = screen.meta?.market_trend;
    if (market?.state) {
      lines.push(`### 大势\n- ${market.index_name || "全指等权"}: ${market.state}${market.tip ? `（${market.tip}）` : ""}`);
    }
    return lines.join("\n");
  } catch {
    return "";
  }
}

export async function POST(req: Request) {
  try {
    const { messages } = await req.json();
    if (!messages || !Array.isArray(messages) || messages.length === 0) {
      return Response.json({ error: "messages 不能为空" }, { status: 400 });
    }

    // 获取本项目已有的市场数据
    const marketContext = await buildMarketContext();

    // 截断历史消息
    const truncatedMessages = truncateMessages(messages);

    const contextMsg = marketContext
      ? `\n\n## 当前市场数据\n${marketContext}`
      : "";

    const stream = await client.chat.completions.create({
      model: process.env.DEEPSEEK_MODEL || "deepseek-chat",
      messages: [
        { role: "system", content: SYSTEM_PROMPT + contextMsg },
        ...truncatedMessages,
      ],
      stream: true,
      max_tokens: 8192,
    });

    const encoder = new TextEncoder();
    const readable = new ReadableStream({
      async start(controller) {
        const reasoningChunks: string[] = [];
        let reasoningFlushed = false;

        function flushReasoning() {
          if (reasoningFlushed || reasoningChunks.length === 0) return;
          reasoningFlushed = true;
          const fullText = reasoningChunks.join("");
          const clean = fullText.replace(/\n+/g, "\n").trim();
          controller.enqueue(encoder.encode(`> **思考过程**\n> ${clean}\n\n---\n\n`));
        }

        try {
          for await (const chunk of stream) {
            const delta = chunk.choices?.[0]?.delta as Record<string, unknown> | undefined;
            if (!delta) continue;

            const rc = delta?.reasoning_content as string | undefined;
            if (rc) {
              reasoningChunks.push(rc);
              continue;
            }

            const content = delta?.content as string | undefined;
            if (content) {
              flushReasoning();
              controller.enqueue(encoder.encode(content));
            }
          }

          flushReasoning();
        } catch (e: unknown) {
          const msg = e instanceof Error ? e.message : String(e);
          console.error("Stream processing error:", msg);
          try {
            flushReasoning();
            controller.enqueue(encoder.encode(`\n\n⚠️ 流处理异常：${msg}`));
          } catch { /* ignore */ }
        } finally {
          try { controller.close(); } catch { /* ignore */ }
        }
      },
    });

    return new Response(readable, {
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        Connection: "keep-alive",
      },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unknown error";
    console.error("Agent API error:", message);

    if (message.includes("401") || message.includes("unauthorized") || message.includes("Unauthorized")) {
      return Response.json({ error: "API 密钥认证失败，请检查 DEEPSEEK_API_KEY" }, { status: 401 });
    }
    if (message.includes("429") || message.includes("rate")) {
      return Response.json({ error: "API 请求过于频繁，请稍后重试" }, { status: 429 });
    }
    if (message.includes("timeout") || message.includes("abort")) {
      return Response.json({ error: "请求超时，请重试" }, { status: 504 });
    }
    return Response.json({ error: `服务内部错误：${message}` }, { status: 500 });
  }
}
