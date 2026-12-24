# ============================================================================
# PTrade 适配层（保持聚宽 API 签名，底层映射到恒生 PTrade API）
# 用途：打板策略.py（聚宽版） → 打板策略-PT.py（PTrade版）
# 参考已验证代码：趋势-pt.py（策略跑通版）+ PT-双翼凌霄5.0.py
# 依据：2026-08-01 PT研究环境第一轮字段打印结果（见 打板策略-PT转化说明.md）
#
# ⚠️ TODO 标注处 = 仍需实盘/第二轮研究环境确认
# ============================================================================

# ---------------------------------------------------------------
# 1. 代码格式转换：聚宽 XSHG/XSHE → PTrade SS/SZ
# ---------------------------------------------------------------

def to_ptrade_code(stock):
    """转换为PTrade代码格式：600000.SS / 000001.SZ"""
    if stock is None:
        return stock
    code = str(stock).strip()
    if code.endswith('.XSHG'):
        return code.replace('.XSHG', '.SS')
    if code.endswith('.XSHE'):
        return code.replace('.XSHE', '.SZ')
    if code.endswith('.SH'):
        return code[:-3] + '.SS'
    if code.endswith('.SZ') or code.endswith('.SS'):
        return code
    raw = code.split('.')[0].zfill(6)
    if raw.startswith(('5', '6', '9')):
        return raw + '.SS'
    return raw + '.SZ'

def to_ptrade_codes(stocks):
    if isinstance(stocks, (list, tuple, set, pd.Index)):
        return [to_ptrade_code(s) for s in stocks]
    return to_ptrade_code(stocks)

def _as_yyyymmdd(date):
    return transform_date(date, 'str').replace('-', '')

# ---------------------------------------------------------------
# 2. 时间与上下文适配
# ---------------------------------------------------------------

def get_current_dt(context):
    current_dt = getattr(context, 'current_dt', None)
    if current_dt is not None:
        return current_dt
    blotter = getattr(context, 'blotter', None)
    if blotter is not None:
        return getattr(blotter, 'current_dt', None)
    return dt.datetime.now()

def get_previous_date(context):
    previous_date = getattr(context, 'previous_date', None)
    if previous_date is not None:
        return previous_date
    try:
        return get_trading_day(-1)
    except Exception:
        return dt.date.today() - dt.timedelta(days=1)

def trade_day_to_str(day):
    if hasattr(day, 'strftime'):
        return day.strftime('%Y-%m-%d')
    return str(day)[:10]

def is_backtest(context):
    return hasattr(context, 'sim_params')

# ---------------------------------------------------------------
# 3. 账户与持仓字段适配（PTrade 字段名与聚宽不同）
# ---------------------------------------------------------------

def portfolio_total_value(context):
    return getattr(context.portfolio, 'total_value',
                   getattr(context.portfolio, 'portfolio_value',
                           getattr(context.portfolio, 'total_assets', 0)))

def portfolio_cash(context):
    return getattr(context.portfolio, 'available_cash',
                   getattr(context.portfolio, 'cash', 0))

def pos_amount(position):
    return getattr(position, 'total_amount', getattr(position, 'amount', 0))

def pos_closeable_amount(position):
    return getattr(position, 'closeable_amount', getattr(position, 'enable_amount', 0))

def pos_cost(position):
    return getattr(position, 'avg_cost', getattr(position, 'cost_basis', 0))

def pos_price(position):
    return getattr(position, 'price', getattr(position, 'last_sale_price', 0))

def pos_security(position):
    return str(getattr(position, 'security', getattr(position, 'sid', '')))

def pos_value(position):
    value = getattr(position, 'value', None)
    if value is not None:
        return value
    return pos_price(position) * pos_amount(position)

# ---------------------------------------------------------------
# 4. 交易日 / 股票列表 / 股票信息 / 板块概念
# ---------------------------------------------------------------

def get_all_trade_days():
    """【修复】PTrade get_all_trades_days 返回 str 数组（'2026-07-29'），
    聚宽业务代码用 i.strftime('%Y-%m-%d') → 统一转成 date 对象"""
    days = get_all_trades_days()
    out = []
    for d in days:
        if isinstance(d, str):
            try:
                out.append(dt.datetime.strptime(d[:10], '%Y-%m-%d').date())
            except Exception:
                continue
        elif isinstance(d, dt.datetime):
            out.append(d.date())
        else:
            out.append(d)
    return out

def get_all_securities(type='stock', date=None):
    """聚宽 get_all_securities('stock', date) → PTrade get_Ashares（返回 list）"""
    if type != 'stock':
        return pd.DataFrame()
    codes = []
    try:
        codes = get_Ashares(_as_yyyymmdd(date) if date else None)
    except Exception:
        try:
            codes = get_Ashares()
        except Exception:
            codes = list(get_trend_data().keys())
    codes = to_ptrade_codes(codes)
    return pd.DataFrame(index=codes)

def _get_blocks_cached(stock):
    """获取股票全部板块（行业/概念），按日缓存，避免重复 get_stock_blocks。
    已验证结构（研究环境打印）：dict，键 GN(概念)/HY(行业)/DY(地域)/ZJHHY(证监会行业)，
    值 = [(板块代码, 板块名), ...]。缓存 (code, name) 对供 get_industry 反查成分股。"""
    stock = to_ptrade_code(stock)
    cache = getattr(g, '_block_cache', {})
    today = str(dt.date.today())
    if cache.get('_date') != today:
        cache.clear()
        cache['_date'] = today
    if stock not in cache:
        try:
            blocks = get_stock_blocks(stock)
            if blocks and isinstance(blocks, dict):
                parsed = {}
                for key, val in blocks.items():
                    if isinstance(val, list):
                        pairs = []
                        for item in val:
                            if isinstance(item, (list, tuple)) and len(item) >= 2:
                                pairs.append((str(item[0]), str(item[1])))
                        parsed[str(key)] = pairs
                cache[stock] = parsed
            else:
                cache[stock] = {}
        except Exception:
            cache[stock] = {}
        g._block_cache = cache
    return cache[stock]

def get_security_info(stock, date=None):
    """模拟聚宽 get_security_info：start_date/display_name/concepts/name。
    concepts 只取 GN（概念）板块 —— 与聚宽 concepts 语义一致；
    HY/DY/ZJHHY 不混入概念热度统计"""
    stock = to_ptrade_code(stock)
    try:
        info = get_stock_info(stock, ['stock_name', 'listed_date', 'de_listed_date'])
        item = info.get(stock, {}) if isinstance(info, dict) else {}
    except Exception:
        item = {}
    name = item.get('stock_name', stock)
    listed_date = item.get('listed_date', '1900-01-01')
    try:
        start_date = dt.datetime.strptime(str(listed_date)[:10], '%Y-%m-%d').date()
    except Exception:
        start_date = dt.date(1900, 1, 1)
    blocks = _get_blocks_cached(stock)
    concept_names = [n for _, n in blocks.get('GN', [])]
    concepts = [{'name': n} for n in concept_names
                if n not in ['转融券标的', '融资融券', '深股通', '沪股通', '国企改革']]
    return SimpleNamespace(display_name=name, name=name,
                           start_date=start_date, concepts=concepts)

def get_security_name(stock):
    try:
        return get_security_info(stock).display_name
    except Exception:
        return str(stock)

# ---------------------------------------------------------------
# 5. 实时行情：get_snapshot（仅实盘可用，回测自动降级日线）
# ---------------------------------------------------------------

_SNAPSHOT_AVAILABLE = None

def get_snapshot_safe(codes):
    global _SNAPSHOT_AVAILABLE
    codes = to_ptrade_codes(codes)
    if isinstance(codes, str):
        codes = [codes]
    if _SNAPSHOT_AVAILABLE is False:
        return {}
    try:
        snaps = get_snapshot(codes)
    except Exception:
        _SNAPSHOT_AVAILABLE = False
        return {}
    if not isinstance(snaps, dict):
        _SNAPSHOT_AVAILABLE = False
        return {}
    _SNAPSHOT_AVAILABLE = True
    return snaps

def get_history_snapshot(codes):
    """回测/研究环境：用日线代替实时快照（已验证 get_history 日线字段齐全）"""
    codes = to_ptrade_codes(codes)
    if isinstance(codes, str):
        codes = [codes]
    if not codes:
        return {}
    fields = ['open', 'close', 'price', 'high_limit', 'low_limit', 'is_open']
    try:
        hist = get_history(1, frequency='1d', field=fields,
                           security_list=codes, fq=None, include=True)
    except Exception:
        hist = None
    if hist is None or getattr(hist, 'empty', True):
        return {}
    result = {}
    if 'code' in hist.columns:
        iterator = hist.groupby('code')
    else:
        iterator = [(codes[0], hist)]
    for code, grp in iterator:
        if grp is None or grp.empty:
            continue
        row = grp.iloc[-1]
        last_px = row.get('price', row.get('close', 0))
        if pd.isna(last_px) or last_px == 0:
            last_px = row.get('close', 0)
        is_open = row.get('is_open', 1)
        result[to_ptrade_code(code)] = {
            'last_px': 0 if pd.isna(last_px) else float(last_px),
            'open_px': 0 if pd.isna(row.get('open', 0)) else float(row.get('open', 0)),
            'up_px': 0 if pd.isna(row.get('high_limit', 0)) else float(row.get('high_limit', 0)),
            'down_px': 0 if pd.isna(row.get('low_limit', 0)) else float(row.get('low_limit', 0)),
            'trade_status': 'TRADE' if is_open == 1 else 'HALT',
        }
    return result

def get_realtime_snapshot(codes):
    codes = to_ptrade_codes(codes)
    is_single = isinstance(codes, str)
    code_list = [codes] if is_single else list(codes)
    snaps = get_snapshot_safe(code_list)
    missing = [code for code in code_list if code not in snaps or not isinstance(snaps.get(code), dict)]
    if missing:
        snaps.update(get_history_snapshot(missing))
    return {codes: snaps.get(codes, {})} if is_single else snaps

class _CurrentDataItem:
    def __init__(self, code, snap=None):
        self.code = code
        self._snap = snap or {}
        self._name = None
        self.has_snapshot = bool(self._snap)
        self.last_price = float(self._snap.get('last_px') or self._snap.get('close_px') or 0)
        self.high_limit = float(self._snap.get('up_px') or 0)
        self.low_limit = float(self._snap.get('down_px') or 0)
        self.day_open = float(self._snap.get('open_px') or self.last_price or 0)
        self.paused = self._snap.get('trade_status') in ['HALT', 'SUSP', 'STOPT', 'DELISTED']

    @property
    def name(self):
        if self._name is None:
            self._name = get_security_name(self.code)
        return self._name

class _CurrentData(dict):
    def __missing__(self, key):
        code = to_ptrade_code(key)
        snap = get_realtime_snapshot(code).get(code, {})
        item = _CurrentDataItem(code, snap)
        self[code] = item
        return item

def get_current_data(stocks=None):
    codes = to_ptrade_codes(stocks) if stocks else []
    if isinstance(codes, str):
        codes = [codes]
    data = _CurrentData()
    if codes:
        snaps = get_realtime_snapshot(codes)
        for code in codes:
            data[code] = _CurrentDataItem(code, snaps.get(code, {}))
    return data

def get_current_tick(stock):
    """聚宽 get_current_tick 兼容：五档盘口。
    仅实盘可用（get_snapshot）；回测返回全0（打板策略对tick均有except兜底）。
    ⚠️ TODO 实盘确认 bid_grp/offer_grp 结构（键类型/元素顺序），
    趋势-pt.py 已验证写法为 {档位: [价格, 量]}"""
    stock = to_ptrade_code(stock)
    snap = get_snapshot_safe(stock).get(stock, {})
    bid = snap.get('bid_grp', {}) or {}
    ask = snap.get('offer_grp', {}) or {}
    tick = {}
    for i in range(1, 6):
        b = bid.get(i, [0, 0])
        a = ask.get(i, [0, 0])
        if not isinstance(b, (list, tuple)):
            b = [0, 0]
        if not isinstance(a, (list, tuple)):
            a = [0, 0]
        tick[f'b{i}_v'] = b[1] if len(b) > 1 else 0
        tick[f'b{i}_p'] = b[0] if len(b) > 0 else 0
        tick[f'a{i}_v'] = a[1] if len(a) > 1 else 0
        tick[f'a{i}_p'] = a[0] if len(a) > 0 else 0
    return tick

# ---------------------------------------------------------------
# 6. ST / 停牌 / 退市 状态过滤
# ---------------------------------------------------------------

def get_status_filtered_stocks(stocks, query_types, date=None):
    stocks = to_ptrade_codes(stocks)
    if isinstance(query_types, str):
        query_types = [query_types]
    valid = list(stocks)
    query_date = _as_yyyymmdd(date) if date is not None else None
    for query_type in query_types:
        try:
            status = get_stock_status(valid, query_type, query_date)
        except Exception:
            status = None
        if not isinstance(status, dict):
            continue
        valid = [stock for stock in valid if status.get(stock) is not True]
    return valid

def get_extras(name, security_list, start_date=None, end_date=None, df=True, count=None):
    """模拟聚宽 get_extras('is_st', ...)。
    返回 df 为转置格式（index=['is_st']），配合聚宽原代码 df.T 后得到 index=code"""
    if name != 'is_st':
        return pd.DataFrame()
    codes = to_ptrade_codes(security_list)
    valid = get_status_filtered_stocks(codes, ['ST', 'DELISTING'], end_date or start_date)
    valid_set = set(valid)
    row = {to_ptrade_code(c): (to_ptrade_code(c) not in valid_set) for c in codes}
    return pd.DataFrame([row], index=['is_st'])

# ---------------------------------------------------------------
# 7. 历史K线：get_history → 聚宽 get_price / attribute_history
# ---------------------------------------------------------------

def _normalize_history(hist, fields, codes, want_code_col):
    """将 get_history 返回结果规范化为聚宽 get_price(panel=False) 风格。
    已验证：批量返回 index=DatetimeIndex（顺序排列，非MultiIndex）+ code 列；
    单代码 index=DatetimeIndex、无 code 列。"""
    if hist is None:
        return pd.DataFrame()
    if isinstance(hist, pd.Series):
        hist = hist.to_frame()
    if not isinstance(hist, pd.DataFrame) or hist.empty:
        return pd.DataFrame()
    hist = hist.copy()
    # 兼容极少数 MultiIndex 情况（保险）
    if isinstance(hist.index, pd.MultiIndex):
        hist = hist.reset_index()
    # 找代码列
    code_col = None
    for cand in ['code', 'security', 'sid', 'stock']:
        if cand in hist.columns:
            code_col = cand
            break
    if code_col is not None:
        hist[code_col] = hist[code_col].map(to_ptrade_code)
        codes = [to_ptrade_code(c) for c in codes]
        if len(codes) == 1 and not want_code_col:
            hist = hist[hist[code_col] == codes[0]].drop(columns=[code_col])
    # index 已是 DatetimeIndex → 直接用
    if isinstance(hist.index, pd.DatetimeIndex):
        return hist.sort_index()
    # 否则尝试从列重建时间索引
    dt_col = None
    for col in hist.columns:
        if col == code_col:
            continue
        if pd.api.types.is_datetime64_any_dtype(hist[col]):
            dt_col = col
            break
    if dt_col is None:
        for cand in ['datetime', 'time', 'date', 'index']:
            if cand in hist.columns:
                dt_col = cand
                break
    if dt_col is not None and dt_col in hist.columns:
        hist[dt_col] = pd.to_datetime(hist[dt_col], errors='coerce')
        hist = hist.set_index(dt_col).sort_index()
    return hist

def _get_price_via_history(codes, start_date, end_date, frequency, fields, count, include=True, fq=None):
    """用 get_history 实现聚宽 get_price（平台原生 get_price 失败时的兜底）"""
    codes = to_ptrade_codes(codes)
    if isinstance(codes, str):
        codes = [codes]
    freq = {'daily': '1d'}.get(frequency, frequency)
    safe_fields = _filter_fields_by_freq(fields or ['close'], freq)
    need_count = count
    if start_date is not None:
        need_count = max(count or 0, 700 if freq == '1d' else 500)
    if not need_count or need_count <= 0:
        need_count = 1
    try:
        hist = get_history(need_count, frequency=freq, field=safe_fields,
                           security_list=codes, fq=fq, include=include)
    except Exception:
        return pd.DataFrame()
    want_code_col = len(codes) > 1
    df = _normalize_history(hist, safe_fields, codes, want_code_col)
    if df.empty:
        return df
    if start_date is not None:
        s = pd.to_datetime(str(start_date))
        df = df[df.index >= s]
    if end_date is not None:
        e = pd.to_datetime(str(end_date))
        df = df[df.index <= e]
    return df

# 探测平台原生 get_price（已验证存在！B1/B2 返回结构与聚宽一致）
try:
    _native_get_price = get_price
except NameError:
    _native_get_price = None

# 【修复】分钟线不支持这些字段（第二轮验证：1m带high_limit/avg/weibi直接报错；
# D4验证1m支持 open/close/high/low/volume/money，money 不在剔除列表）
_UNSUPPORTED_MIN_FIELDS = {'high_limit', 'low_limit', 'preclose', 'is_open',
                           'avg', 'weibi', 'paused'}

def _filter_fields_by_freq(fields, freq):
    if not fields:
        return ['close']
    fields = list(fields)
    if freq not in ('1d', 'daily', 'D'):
        return [f for f in fields if f not in _UNSUPPORTED_MIN_FIELDS]
    return fields

def get_price(security, start_date=None, end_date=None, frequency='1d', fields=None,
              count=None, panel=False, skip_paused=True, fill_paused=None, fq=None):
    """聚宽 get_price 兼容：
    - 批量返回带 code 列，单代码返回日期索引（无 code 列）【已验证平台原生即如此】
    - end_date 含当天
    - frequency: '1d'/'daily'/'1m'（'daily' 转 '1d'）
    【修复】分钟线自动剔除不支持的字段；start_date 含时间部分时走 fallback（平台不支持）"""
    codes = to_ptrade_codes(security)
    single = not isinstance(codes, list)
    code_list = [codes] if single else list(codes)
    freq = {'daily': '1d'}.get(frequency, frequency)
    safe_fields = _filter_fields_by_freq(fields or ['close'], freq)
    use_native = True
    if start_date is not None and ':' in str(start_date):
        use_native = False  # 平台 get_price start_date 时间切片返回None（K1验证）
    if _native_get_price is not None and use_native:
        try:
            kwargs = {}
            if start_date is not None:
                kwargs['start_date'] = str(start_date)
            if end_date is not None:
                kwargs['end_date'] = str(end_date)
            if count is not None:
                kwargs['count'] = count
            if fq is not None:
                kwargs['fq'] = fq
            # 【修复】不传 skip_paused/fill_paused/panel（平台签名无此参数，K3 TypeError验证）
            df = _native_get_price(code_list[0] if single else code_list,
                                   frequency=freq,
                                   fields=safe_fields,
                                   **kwargs)
            if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
                return df
        except Exception:
            pass
    return _get_price_via_history(code_list, start_date, end_date, frequency, safe_fields, count, fq=fq)

def attribute_history(security, count, unit='1d', fields=None, skip_paused=True):
    """聚宽 attribute_history 兼容：返回整数索引 DataFrame（0..count-1，-1为最新）"""
    security = to_ptrade_code(security)
    freq = {'daily': '1d'}.get(unit, unit)
    try:
        data = get_history(count, frequency=freq, field=fields, security_list=security,
                           fq=None, include=False)
    except Exception:
        data = None
    if data is None:
        return pd.DataFrame()
    if isinstance(data, pd.Series):
        data = data.to_frame()
    if not isinstance(data, pd.DataFrame) or data.empty:
        return pd.DataFrame()
    data = data.sort_index().reset_index(drop=True)
    return data

# ---------------------------------------------------------------
# 8. 集合竞价数据 get_call_auction（⚠️ 回测/实盘分层方案）
# ---------------------------------------------------------------
# 背景：PT平台无"历史竞价"API。
#   - 实盘：get_snapshot 可用 → 盘中09:15-09:25轮询采集（get_snapshot快照）
#   - 回测：get_snapshot 不可用 → 降级用 get_history 1m 的 09:25 竞价根（若存在）
#   - 实盘若另有 get_tick_data（可按时间段回溯tick）→ 优先使用
# ⚠️ TODO 第二轮研究环境确认：get_history 1m 是否含 09:25 竞价根（count=250 看首根时间）

def auction_snapshot_collector(context):
    """实盘竞价轮询采集（挂 run_interval，09:15:00-09:25:30 期间每N秒采集）。
    候选池：g.auction_watch_pool（在选股完成后由 buy 初始化时设置，或手动配置）。
    采集结果存 g.auction_cache[code] = [(HH:MM:SS, price, vol), ...]
    ⚠️ TODO 实盘确认 get_snapshot 中"竞价累计成交量"字段名（vol/volume/...）"""
    now = get_current_dt(context)
    if not (now.hour == 9 and 15 <= now.minute <= 25):
        return
    if now.minute == 25 and now.second > 30:
        return
    codes = getattr(g, 'auction_watch_pool', None)
    if not codes:
        return
    codes = to_ptrade_codes(codes)
    snaps = get_snapshot_safe(codes)
    cache = getattr(g, 'auction_cache', {})
    t_str = now.strftime('%H:%M:%S')
    for code in codes:
        snap = snaps.get(code)
        if not isinstance(snap, dict):
            continue
        price = snap.get('last_px') or snap.get('price') or 0
        vol = snap.get('vol') or snap.get('volume') or snap.get('total_vol') or 0
        if price is None or price == 0:
            continue
        cache.setdefault(code, []).append((t_str, float(price), float(vol)))
    g.auction_cache = cache

def _is_trade_env():
    """实盘判断。第四轮验证：get_tick 无法指定历史日期（总返回最近交易日）→
    回测中必须禁用（未来数据），只用日线近似；实盘用 get_tick/轮询缓存"""
    try:
        return bool(is_trade())
    except Exception:
        return False

def _auction_from_trend_data(codes, date_str):
    """【官方竞价接口】get_trend_data(date, stocks) —— 获取集中竞价期间代码数据，
    研究/回测/交易三模块可用（API文档+第五轮实测确认）。
    返回 dict {code: {time_stamp(YYYYMMDDHHMM), hq_px(竞价价==开盘价),
    wavg_px(加权价), business_amount(竞价量,股), business_balance(竞价额,元), amount}}。
    单点数据（无09:15-09:24多时间点）→ 寒菱稳定性维度自动0分"""
    try:
        data = get_trend_data(date=date_str.replace('-', ''), stocks=codes)
    except Exception:
        try:
            data = get_trend_data(stocks=codes)
        except Exception:
            return pd.DataFrame()
    if not isinstance(data, dict):
        return pd.DataFrame()
    frames = []
    for code in codes:
        try:
            item = data.get(code)
            if not item:
                continue
            if isinstance(item, dict):
                px = float(item.get('hq_px', 0) or 0)
                vol = float(item.get('business_amount', 0) or 0)
                if px <= 0:
                    continue
                ts = str(item.get('time_stamp', 0))
                t_str = '09:25:00'
                if len(ts) >= 12 and ts.isdigit():
                    t_str = f"{ts[8:10]}:{ts[10:12]}:00"
                frames.append({'code': code, 'time': t_str,
                               'current': px, 'volume': vol})
        except Exception:
            continue
    if not frames:
        return pd.DataFrame()
    return pd.DataFrame(frames)[['code', 'time', 'current', 'volume']]

def _auction_from_tick(codes, date_str):
    """实盘兜底：get_tick 取 09:25:00 竞价撮合点（第三轮验证：get_tick(CODE) 返回最近交易日
    全天tick，首行 09:25:00 为竞价撮合：hq_px=竞价价(开盘价) volume=竞价量 money=竞价额）
    ⚠️ 仅实盘可用（回测中 get_tick 返回的是"今天"的数据 = 未来数据！）"""
    frames = []
    for code in codes:
        try:
            raw = _pt_get_tick(code)
            if raw is None or not isinstance(raw, pd.DataFrame) or raw.empty:
                continue
            if not isinstance(raw.index, pd.DatetimeIndex):
                continue
            times = raw.index
            mask = (times.hour == 9) & (times.minute.isin([24, 25]))
            sub = raw[mask]
            if sub.empty:
                continue
            row = sub.iloc[-1]
            frames.append({'code': code,
                           'time': str(row.name.strftime('%H:%M:%S')),
                           'current': float(row.get('hq_px', 0) or 0),
                           'volume': float(row.get('volume', 0) or 0)})
        except Exception:
            continue
    if not frames:
        return pd.DataFrame()
    return pd.DataFrame(frames)[['code', 'time', 'current', 'volume']]

def _auction_from_daily(codes, date_str):
    """回测/默认：日线近似。
    集合竞价撮合价 == 开盘价 → current=open（准确！竞价涨幅/竞价涨停判定都正确）；
    volume=NaN（竞价量日线没有 → 量类评分自动0分；
    NaN 比较=False → 不会误伤弱转强 '竞价量<3%剔除' 逻辑）"""
    try:
        df = get_price(codes, end_date=date_str, frequency='1d',
                       fields=['open'], count=1)
        if df is None or df.empty or 'code' not in df.columns:
            return pd.DataFrame()
        df = df.dropna(subset=['open'])
        out = pd.DataFrame({
            'code': df['code'].tolist(),
            'time': ['09:25:00'] * len(df),
            'current': df['open'].tolist(),
            'volume': [float('nan')] * len(df),
        })
        return out
    except Exception:
        return pd.DataFrame()

# 探测平台原生 get_tick（第三轮验证存在；第四轮确认仅返回最近交易日，实盘专用）
try:
    _pt_get_tick = get_tick
except NameError:
    _pt_get_tick = None

def get_call_auction(security, start_date=None, end_date=None, fields=None):
    """
    聚宽 get_call_auction 兼容（打板策略核心数据，09:15-09:25 集合竞价）。
    数据来源优先级：
      1. g.auction_cache（实盘轮询采集的快照序列，多时间点含稳定性）
      2. get_trend_data（官方集中竞价接口，研究/回测/交易三模块可用）
      3. 实盘：get_tick 09:25:00 竞价撮合点（当日数据）
      4. 回测/默认：日线近似 —— current=open（竞价价准确），volume=NaN（量类降级）
    返回：DataFrame，列 code/time/current/volume（聚宽风格）
    """
    codes = to_ptrade_codes(security)
    if isinstance(codes, str):
        codes = [codes]
    if not codes:
        return pd.DataFrame()
    start_dt = pd.to_datetime(str(start_date)) if start_date else None
    date_key = (start_dt or pd.Timestamp.now()).strftime('%Y-%m-%d')

    # ---- 1. 实盘轮询缓存（多时间点） ----
    cache = getattr(g, 'auction_cache', {})
    frames = []
    for code in codes:
        seq = cache.get(code)
        if seq:
            df = pd.DataFrame(seq, columns=['time', 'current', 'volume'])
            df['code'] = code
            frames.append(df)
    if frames:
        result = pd.concat(frames, ignore_index=True).sort_values('time').reset_index(drop=True)
        return result

    # ---- 2. 官方竞价接口 get_trend_data ----
    try:
        result = _auction_from_trend_data(codes, date_key)
        if not result.empty:
            return result
    except Exception:
        pass

    # ---- 3. 实盘：get_tick 当天竞价撮合 ----
    if _is_trade_env() and _pt_get_tick is not None:
        result = _auction_from_tick(codes[:50], date_key)
        if not result.empty:
            return result

    # ---- 4. 回测/默认：日线近似 ----
    return _auction_from_daily(codes, date_key)

# ---------------------------------------------------------------
# 9. 财务数据：get_valuation（流通市值/总市值/PE）
# ---------------------------------------------------------------

def find_market_cap_column(df):
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    # 【修复】PT平台 valuation 表列名为 total_value(总市值)/float_value(流通市值)，
    # float_value 必须排在 total_value 之前，否则流通市值会被误判成总市值
    candidates = [
        'circulating_market_cap', 'circulating_market_value', 'circulation_market_value',
        'circulation_value', 'float_market_cap', 'float_mv', 'float_value',
        'free_float_market_cap', 'negotiable_value', 'negotiablemv', 'a_circulating_market_value',
        'market_cap', 'market_value', 'total_market_cap', 'total_value'
    ]
    lower_cols = {str(col).lower(): col for col in df.columns}
    for name in candidates:
        if name.lower() in lower_cols:
            return lower_cols[name.lower()]
    for col in df.columns:
        low = str(col).lower()
        if ('circulat' in low or 'float' in low or 'negotiable' in low) and (
                'cap' in low or 'value' in low or 'mv' in low):
            return col
    for col in df.columns:
        low = str(col).lower()
        if ('market' in low or low.endswith('mv')) and ('cap' in low or 'value' in low or 'mv' in low):
            return col
    return None

def normalize_market_cap_to_yi(values):
    """PTrade 估值单位可能是 元/万元/亿元，统一转成亿元"""
    series = pd.to_numeric(values, errors='coerce')
    median = series.dropna().median()
    if pd.isna(median):
        return series
    if median > 1000000:
        return series / 1e8
    if median > 10000:
        return series / 10000.0
    return series

def get_valuation(stock, start_date=None, end_date=None, fields=None):
    """聚宽 get_valuation 兼容。
    已验证：PT平台 valuation 表列名 total_value(总市值,元)/float_value(流通市值,元)/
    pe_ttm/pe_dynamic/pe_static，单位统一归一化为亿元。
    指定日期取不到时自动往前回退（财务日频文件可能滞后）。"""
    stock = to_ptrade_code(stock)
    date_str = _as_yyyymmdd(end_date or start_date)
    cand_dates = [date_str]
    try:
        d0 = dt.datetime.strptime(date_str, '%Y%m%d').date()
        for i in range(1, 8):
            cand_dates.append((d0 - dt.timedelta(days=i)).strftime('%Y%m%d'))
    except Exception:
        pass
    cand_dates.append(None)  # 最后尝试最新
    df = None
    for cand in cand_dates:
        for use_df in (True, False):
            try:
                df = get_fundamentals(stock, 'valuation', date=cand, is_dataframe=use_df)
            except Exception:
                df = None
            if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
                break
        if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
            break
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    df = df.copy()
    cap_col = find_market_cap_column(df)
    if cap_col and 'circulating_market_cap' not in df.columns:
        df['circulating_market_cap'] = normalize_market_cap_to_yi(df[cap_col])
    for cand in ['total_market_cap', 'total_market_value', 'total_cap', 'total_value', 'market_cap']:
        if cand in df.columns and 'market_cap' not in df.columns:
            df['market_cap'] = normalize_market_cap_to_yi(df[cand])
            break
    for cand in ['pe_ratio', 'pe', 'pe_ttm', 'pe_dynamic', 'pe_lyr']:
        if cand in df.columns and 'pe_ratio' not in df.columns:
            df['pe_ratio'] = pd.to_numeric(df[cand], errors='coerce')
            break
    return df

# ---------------------------------------------------------------
# 10. 行业/板块（第三轮确认：get_industry_stocks 可用，板块强度因子恢复）
# ---------------------------------------------------------------

def get_industry(stock, date=None):
    """聚宽 get_industry 兼容：返回 {行业代码: 行业名}。
    行业代码来自 get_stock_blocks 的 HY 板块（如 '480300.XBHS'），
    供 get_industry_stocks 反查成分股"""
    stock = to_ptrade_code(stock)
    blocks = _get_blocks_cached(stock)
    hy = blocks.get('HY', [])
    return {code: name for code, name in hy}

# 探测平台原生 get_industry_stocks（第三轮确认存在，签名 (security)）
try:
    _pt_get_industry_stocks = get_industry_stocks
except NameError:
    _pt_get_industry_stocks = None

def get_industry_stocks(industry_code, date=None):
    """聚宽 get_industry_stocks 兼容：返回行业成分股（PT平台签名 (security)）"""
    if not industry_code:
        return []
    try:
        r = _pt_get_industry_stocks(str(industry_code))
        if isinstance(r, list):
            return [to_ptrade_code(s) for s in r]
    except Exception:
        pass
    return []

# ---------------------------------------------------------------
# 11. 下单（平台原生 order_target_value / order_target）
# ---------------------------------------------------------------
# 说明：研究环境无订单API（NameError），实盘/回测环境存在（趋势-pt.py 实盘在用）。
# ⚠️ TODO 实盘确认订单API签名（是否支持 limit_price 参数，打板排队需挂涨停价）

try:
    _native_order_target_value = order_target_value
except NameError:
    _native_order_target_value = None
try:
    _native_order_target = order_target
except NameError:
    _native_order_target = None

def order_target_value(security, value, **kwargs):
    """聚宽 order_target_value 兼容（按目标金额下单）"""
    security = to_ptrade_code(security)
    if _native_order_target_value is not None:
        return _native_order_target_value(security, value, **kwargs)
    log.error(f"【PT适配】平台无 order_target_value，跳过: {security}")
    return None

def order_target(security, amount, **kwargs):
    """聚宽 order_target 兼容（按目标数量下单，0=清仓）"""
    security = to_ptrade_code(security)
    if _native_order_target is not None:
        return _native_order_target(security, amount, **kwargs)
    log.error(f"【PT适配】平台无 order_target，跳过: {security}")
    return None

# ---------------------------------------------------------------
# 12. 其他兜底
# ---------------------------------------------------------------

def get_factor_values(security_list, factor, end_date=None, count=None):
    """jqfactor 因子（原策略中 get_factor_filter_df 未被调用，此处空实现兜底）"""
    return {}
