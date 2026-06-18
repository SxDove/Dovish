"""添加 M 维度计分"""
with open("app/services/canslim.py", "r", encoding="utf-8") as f:
    content = f.read()

# Find the M dimension section by searching for the unique pattern
import re
# Match: comment line then d['M'] = {
pattern = r"(    # ── M:.*?\n    d\['M'\] = \{)"
match = re.search(pattern, content)
if match:
    old_text = match.group(1)
    new_text = "    # ── M: 沪深300 > 200日均线 ──\n    if market_ok:\n        score += 1\n    d['M'] = {"
    content = content.replace(old_text, new_text, 1)
    with open("app/services/canslim.py", "w", encoding="utf-8") as f:
        f.write(content)
    print("Fixed")
else:
    print("Pattern not found")
    # Fallback: find by unique text
    idx = content.find("market_ok")
    if idx > 0:
        print("Context:", repr(content[max(0,idx-80):idx+20]))
