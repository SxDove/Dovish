# -*- coding: utf-8 -*-
import os, urllib.request, sys, re
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
COOKIE = os.environ.get("THS_COOKIE", "").strip()
if not COOKIE:
    raise SystemExit("缺少 THS_COOKIE 环境变量；请先在同花顺网页登录后配置请求 Cookie。")
def g(url):
    req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0 Chrome/120 Safari/537.36","Cookie":COOKIE,"Referer":"https://q.10jqka.com.cn/"})
    return urllib.request.urlopen(req, timeout=15).read().decode("gbk","ignore")

t = g("https://q.10jqka.com.cn/thshy/")
pairs = re.findall(r'detail/code/(\d+)[^>]*>\s*([^<]+)</a>', t)
seen = {}
for code, name in pairs:
    name = name.strip()
    if name and name not in seen:
        seen[name] = code
inds = sorted(seen)
print(f"THS 行业板块共 {len(inds)} 个:")
print("、".join(inds))
