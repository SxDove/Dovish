def run_decision_tree(r: dict) -> dict:
    """决策树: 判断今日状态 + 对比昨日 → 输出动作"""
    steps = []
    blocked = None
    bias = r.get("confluence", {}).get("bias", "中性")

    # ─── Step 1~5: 判断今日状态 ───
    regime = r.get("regime", {}).get("regime", "")
    if regime == "趋势明确":
        steps.append({"name": "市场环境", "passed": True, "reason": "趋势明确"})
    else:
        steps.append({"name": "市场环境", "passed": False, "reason": f"{regime}"})
        blocked = "step1"

    pos = r.get("trend", {}).get("position", "")
    if blocked is None:
        if "上方" in pos or "下方" in pos:
            steps.append({"name": "趋势结构", "passed": True, "reason": f"价格{pos}"})
        else:
            steps.append({"name": "趋势结构", "passed": False, "reason": "方向不明"})
            blocked = "step2"

    conf_count = r.get("confluence", {}).get("confluence", "0/6")
    conf_num = int(conf_count.split("/")[0]) if "/" in conf_count else 0
    if blocked is None:
        if conf_num >= 4:
            steps.append({"name": "共振度", "passed": True, "reason": f"{conf_count}共振"})
        else:
            steps.append({"name": "共振度", "passed": False, "reason": f"{conf_count}信号不足"})
            blocked = "step3"

    ewo_dir = r.get("ewo", {}).get("direction", "")
    if blocked is None:
        if ewo_dir == bias or bias == "中性" or ewo_dir == "中性":
            steps.append({"name": "EWO动量", "passed": True, "reason": f"{ewo_dir}一致"})
        else:
            steps.append({"name": "EWO动量", "passed": False, "reason": f"EWO={ewo_dir}方向={bias}"})
            blocked = "step4"

    per_state = r.get("per", {}).get("state", "")
    if blocked is None:
        if per_state == "pending_sell" and bias == "偏多":
            steps.append({"name": "PER", "passed": False, "reason": "短期过热"})
            blocked = "step5"
        elif per_state == "pending_buy" and bias == "偏空":
            steps.append({"name": "PER", "passed": False, "reason": "短期过冷"})
            blocked = "step5"
        else:
            steps.append({"name": "PER", "passed": True, "reason": "正常"})

    # ─── 今日状态 ───
    all_pass = blocked is None
    if all_pass:
        today_state = "做多" if bias == "偏多" else "做空" if bias == "偏空" else "观望"
    else:
        today_state = "观望"

    # ─── 昨日状态 ───
    prev_bias = r.get("prev", {}).get("bias", "中性")
    prev_blocked = r.get("prev", {}).get("blocked", True)
    if not prev_blocked:
        prev_state = "做多" if prev_bias == "偏多" else "做空" if prev_bias == "偏空" else "观望"
    else:
        prev_state = "观望"

    # ─── 决策矩阵（9种组合） ───
    action_map = {
        ("做空", "做空"): "不看",
        ("做空", "观望"): "观望",
        ("做空", "做多"): "买入",
        ("观望", "做空"): "不看",
        ("观望", "观望"): "观望",
        ("观望", "做多"): "买入",
        ("做多", "做空"): "卖出",   # 下面特殊处理减半
        ("做多", "做多"): "持有",
    }

    action = action_map.get((prev_state, today_state), "观望")

    # 特殊情况：做多→做空，区分减半和卖出
    if prev_state == "做多" and today_state == "做空":
        action = "减半" if blocked in ("step3", "step4", "step5") else "卖出"

    # 做多→观望：也是看卡在哪
    if prev_state == "做多" and today_state == "观望":
        action = "减半" if blocked in ("step3", "step4", "step5") else "卖出"

    # 置信度
    confidence = min(conf_num * 20, 100) if all_pass else 0

    blocked_names = {"step1": "市场环境", "step2": "趋势", "step3": "共振", "step4": "EWO", "step5": "PER"}
    summary = f"昨日{prev_state}→今日{today_state}" if today_state == "做多" or today_state == "做空" else f"昨{prev_state}→今{today_state}"
    summary += f"→{action}"

    return {
        "decision": today_state,
        "action": action,
        "confidence": confidence,
        "steps": steps,
        "summary": summary,
        "prev_state": prev_state,
        "today_state": today_state,
    }
