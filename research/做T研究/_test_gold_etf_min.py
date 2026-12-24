import re, ast, json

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

# 黄金ETF 518880 华安黄金ETF (沪市, 5开头 → sh)
code = "518880"

# 1) 实时行情
q = ns["tencent_quote"]([code])[code]
print("=== 实时行情 ===")
print({k: q[k] for k in ("name", "price", "change_pct", "open", "high", "low", "amount_wan") if k in q})

# 2) 腾讯分钟K线 (m1 1分钟 / m5 5分钟)
import urllib.request, gzip
def tencent_min(code, period):
    pre = ("sh" if code.startswith("5") else "bj" if code.startswith(("92","8")) else "sz") 
    url = f"https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={pre}{code},{period},,320"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = r.read()
    try:
        j = json.loads(data.decode("utf-8"))
    except Exception:
        j = json.loads(gzip.decompress(data).decode("utf-8"))
    node = j["data"][f"{pre}{code}"]
    key = "m1" if period == "m1" else "m5"
    rows = node.get(key) or node.get("data") or []
    return rows

for per in ("m1", "m5"):
    rows = tencent_min(code, per)
    print(f"\n=== {per} 分钟K线 {len(rows)} 根 ===")
    for r in rows[-3:]:
        print(r)
