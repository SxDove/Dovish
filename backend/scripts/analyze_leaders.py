"""
25个题材龙头新闻情感分析
- 取每个题材的第一个代码
- 拉东方财富新闻
- LLM 分析情感
- 存结果到 data/leader_analysis.json
"""
import os, sys, json, time, logging
from pathlib import Path

# 添加 backend 到路径
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# 25个龙头（每个题材第一个）
LEADERS = [
    ("688655", "半导体"), ("688256", "算力硬件"), ("688400", "人工智能"),
    ("002181", "AI应用"), ("300083", "人形机器人"), ("300083", "低空经济"),
    ("688531", "商业航天"), ("688418", "量子科技"), ("301599", "锂电池"),
    ("688155", "新能源汽车"), ("688800", "光伏"), ("688141", "储能"),
    ("300632", "固态电池"), ("002645", "稀土永磁"), ("002192", "有色金属"),
    ("300762", "军工"), ("600150", "高端装备"), ("688189", "创新药"),
    ("000790", "中药"), ("002640", "消费电子"), ("600519", "食品饮料"),
    ("000783", "券商"), ("601398", "银行"), ("688155", "数据要素"),
    ("002929", "信创"),
]

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)
RESULTS_FILE = DATA_DIR / "leader_analysis.json"


def load_existing():
    if RESULTS_FILE.exists():
        with open(RESULTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_results(results):
    with open(RESULTS_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    logger.info(f"已保存 {len(results)} 只股票的分析结果")


def analyze_with_llm(news_list):
    """用 DeepSeek 分析新闻情感"""
    from openai import OpenAI
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")

    client = OpenAI(
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )

    prompt = f"""分析以下新闻对该公司的影响，返回 JSON：
{{
  "sentiment": "positive/negative/neutral",
  "strength": "major/moderate/minor",
  "score": -1.0~1.0,
  "summary": "一句话总结",
  "key_topics": ["主题1", "主题2"]
}}

新闻：
{json.dumps(news_list, ensure_ascii=False, indent=2)}
"""

    try:
        resp = client.chat.completions.create(
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=500,
            response_format={"type": "json_object"},
        )
        text = resp.choices[0].message.content
        return json.loads(text)
    except Exception as e:
        logger.warning(f"LLM 分析失败: {e}")
        return {"sentiment": "neutral", "strength": "minor", "score": 0, "summary": f"分析失败: {e}", "key_topics": []}


def main():
    import akshare as ak
    existing = load_existing()
    seen_codes = set(existing.keys())

    # 去重（按代码）
    unique = []
    seen = set()
    for code, theme in LEADERS:
        if code not in seen:
            seen.add(code)
            unique.append((code, theme))
    logger.info(f"共 {len(unique)} 只股票需要分析")

    for i, (code, theme) in enumerate(unique):
        if code in seen_codes:
            logger.info(f"[{i+1}/{len(unique)}] {code} 已有结果，跳过")
            continue

        logger.info(f"[{i+1}/{len(unique)}] {code} ({theme}) 获取新闻...")
        try:
            df = ak.stock_news_em(symbol=code)
        except Exception as e:
            logger.warning(f"  {code} 新闻获取失败: {e}")
            existing[code] = {"code": code, "theme": theme, "news_count": 0, "error": str(e)}
            continue

        if df.empty:
            existing[code] = {"code": code, "theme": theme, "news_count": 0, "sentiment": "neutral", "score": 0}
            continue

        news_list = []
        for _, row in df.head(5).iterrows():
            news_list.append({
                "title": str(row.get("新闻标题", "")),
                "content": str(row.get("新闻内容", ""))[:150],
                "source": str(row.get("文章来源", "")),
                "time": str(row.get("发布时间", "")),
            })

        logger.info(f"  获取到 {len(news_list)} 条新闻，LLM 分析中...")
        sentiment = analyze_with_llm(news_list)

        existing[code] = {
            "code": code,
            "theme": theme,
            "name": str(df.iloc[0].get("新闻标题", ""))[:20] if not df.empty else "",
            "news_count": len(news_list),
            "sentiment": sentiment.get("sentiment", "neutral"),
            "strength": sentiment.get("strength", "minor"),
            "score": sentiment.get("score", 0),
            "summary": sentiment.get("summary", ""),
            "key_topics": sentiment.get("key_topics", []),
            "news": news_list,
        }
        save_results(existing)

        if i < len(unique) - 1:
            time.sleep(1.5)  # 限流保护

    logger.info("全部完成！")
    print(f"\n结果已保存至: {RESULTS_FILE}")


if __name__ == "__main__":
    main()
