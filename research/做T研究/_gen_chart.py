import re, ast, json, urllib.request, gzip, datetime

SKILL = r"C:\Users\86134\.agents\skills\a-stock-data\SKILL.md"
src = open(SKILL, encoding="utf-8").read()
blocks = re.findall(r"```python\n(.*?)```", src, re.DOTALL)
ns = {}
for bi, b in enumerate(blocks):
    try:
        tree = ast.parse(b)
    except SyntaxError:
        continue
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Import, ast.ImportFrom)):
            keep = True
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            t = node.targets[0]
            tname = t.id if isinstance(t, ast.Name) else ""
            keep = (not isinstance(node.value, ast.Call)) or tname.startswith("_") or tname.isupper()
        else:
            keep = False
        if keep:
            try:
                exec(compile(ast.Module(body=[node], type_ignores=[]), f"<b{bi}>", "exec"), ns)
            except Exception:
                pass

code = "518880"
q = ns["tencent_quote"]([code])[code]

def fetch_min(code, period, n=320):
    pre = "sh" if code.startswith("5") else "bj" if code.startswith(("92", "8")) else "sz"
    url = f"https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={pre}{code},{period},,{n}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = r.read()
    try:
        j = json.loads(data.decode("utf-8"))
    except Exception:
        j = json.loads(gzip.decompress(data).decode("utf-8"))
    node = j["data"][f"{pre}{code}"]
    rows = node.get(period) or node.get("data") or []
    out = []
    for r in rows:
        # [time, open, close, high, low, volume, {}, turnover]
        t = r[0]; o = float(r[1]); c = float(r[2]); h = float(r[3]); l = float(r[4]); v = float(r[5])
        ts = f"{t[:4]}-{t[4:6]}-{t[6:8]} {t[8:10]}:{t[10:12]}"
        out.append({"t": ts, "o": o, "c": c, "h": h, "l": l, "v": v})
    return out

data_m1 = fetch_min(code, "m1")
data_m5 = fetch_min(code, "m5")

def ma(rows, n):
    closes = [r["c"] for r in rows]
    res = []
    for i in range(len(closes)):
        if i < n - 1:
            res.append(None)
        else:
            res.append(round(sum(closes[i-n+1:i+1]) / n, 4))
    return res

ma5 = ma(data_m5, 5); ma10 = ma(data_m5, 10); ma20 = ma(data_m5, 20)

# build ECharts data arrays
times = [r["t"] for r in data_m5]
ohlc = [[r["o"], r["c"], r["l"], r["h"]] for r in data_m5]
vols = [r["v"] for r in data_m5]

cfg = {
    "title": f"{q['name']} ({code}) 分时K线 · 做T研究",
    "subtitle": f"实时 {q['price']}  涨跌 {q['change_pct']}%  更新 {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}",
    "times": times,
    "ohlc": ohlc,
    "ma5": ma5, "ma10": ma10, "ma20": ma20,
    "vols": vols,
    "period": "5分钟",
}

html = """<!DOCTYPE html><html lang="zh"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
<style>
  body {{ font-family: "Microsoft YaHei", sans-serif; background: #111; color: #eee; margin: 0; padding: 16px; }}
  h1 {{ font-size: 20px; margin: 4px 0 2px; }}
  .sub {{ color: #999; font-size: 13px; margin-bottom: 12px; }}
  #chart {{ width: 100%; height: 680px; }}
  .tags span {{ background: #222; padding: 2px 8px; border-radius: 4px; margin-right: 6px; font-size: 12px; color:#bbb; }}
</style></head><body>
<h1>{title}</h1>
<div class="sub">{subtitle} · 周期：{period}</div>
<div class="tags"><span>🟥 红=涨</span><span>🟩 绿=跌</span><span>MA5/10/20</span><span>底部=成交量</span></div>
<div id="chart"></div>
<script>
const cfg = __CFG__;
const upColor = '#e64646', downColor = '#2b9a48';
const times = cfg.times;
const ohlc = cfg.ohlc;
const vols = cfg.vols.map((v, i) => ({ value: v, itemStyle: { color: ohlc[i][1] >= ohlc[i][0] ? upColor : downColor } }));
const axis = { axisLine: { lineStyle: { color: '#444' } }, axisLabel: { color: '#999' } };
const chart = echarts.init(document.getElementById('chart'));
chart.setOption({
  animation: false,
  legend: { data: ['K线','MA5','MA10','MA20'], textStyle: { color: '#ccc' }, top: 0 },
  tooltip: { trigger: 'axis', axisPointer: { type: 'cross' }, backgroundColor: '#222', borderColor: '#555', textStyle:{color:'#eee'} },
  grid: [ { left: 50, right: 20, top: 40, height: '55%' }, { left: 50, right: 20, top: '72%', height: '18%' } ],
  xAxis: [ { type: 'category', data: times, boundaryGap: true, ...axis },
           { type: 'category', gridIndex: 1, data: times, ...axis } ],
  yAxis: [ { scale: true, splitLine: { lineStyle: { color: '#2a2a2a' } }, axisLabel: { color: '#999' } },
           { gridIndex: 1, splitNumber: 2, axisLabel: { color: '#999' } } ],
  dataZoom: [ { type: 'inside', xAxisIndex: [0,1], start: 55, end: 100 },
              { type: 'slider', xAxisIndex: [0,1], bottom: 0, start: 55, end: 100 } ],
  series: [
    { name: 'K线', type: 'candlestick', data: ohlc,
      itemStyle: { color: upColor, color0: downColor, borderColor: upColor, borderColor0: downColor } },
    { name: 'MA5', type: 'line', data: cfg.ma5, smooth: true, showSymbol: false, lineStyle: { width: 1, color: '#f5c84c' } },
    { name: 'MA10', type: 'line', data: cfg.ma10, smooth: true, showSymbol: false, lineStyle: { width: 1, color: '#5cc8f5' } },
    { name: 'MA20', type: 'line', data: cfg.ma20, smooth: true, showSymbol: false, lineStyle: { width: 1, color: '#d28df5' } },
    { name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: vols }
  ]
});
window.addEventListener('resize', () => chart.resize());
</script></body></html>"""

html = html.replace("__CFG__", json.dumps(cfg, ensure_ascii=False))
# CSS braces were double-escaped for a non-f-string; collapse them so rules apply
html = html.replace("{{", "{").replace("}}", "}")
html = (html.replace("{title}", cfg["title"])
           .replace("{subtitle}", cfg["subtitle"])
           .replace("{period}", cfg["period"]))
out = r"C:\Users\86134\Desktop\Dovish\research\做T研究\黄金ETF做T分时K线.html"
with open(out, "w", encoding="utf-8") as f:
    f.write(html)
print("saved:", out)
print("m5 bars:", len(data_m5), "| m1 bars:", len(data_m1))
