"""Curated ETF/LOF pool displayed by the sector overview page.

The catalog is application configuration. Market facts always come from
PostgreSQL; ingestion uses the same codes so the page and sync job cannot drift.
"""
from __future__ import annotations

from typing import NamedTuple


class EtfPoolItem(NamedTuple):
    ts_code: str
    name: str
    attr: str
    industry: str


# 2026-08 定稿，2026-09 补齐海外美股生物科技与大数据 ETF；保留原页面顺序。
# 大宗商品/海外/港股/行业主题，共 66 只。
ETF_POOL: tuple[EtfPoolItem, ...] = (
    # ── 大宗商品 ──
    EtfPoolItem("518880.SH", "黄金ETF", "大宗商品", "贵金属"),
    EtfPoolItem("161226.SZ", "国投白银LOF", "大宗商品", "贵金属"),
    EtfPoolItem("501018.SH", "南方原油", "大宗商品", "能源"),
    EtfPoolItem("159985.SZ", "豆粕ETF", "大宗商品", "农产品"),
    EtfPoolItem("159698.SZ", "粮食ETF", "大宗商品", "农产品"),
    EtfPoolItem("159980.SZ", "有色期货ETF", "大宗商品", "有色期货"),
    # ── 海外市场 ──
    EtfPoolItem("513310.SH", "中韩芯片", "海外", "半导体"),
    EtfPoolItem("513100.SH", "纳指ETF", "海外", "美股指数"),
    EtfPoolItem("159502.SZ", "标普生物科技ETF", "海外", "美股生物科技"),
    EtfPoolItem("513290.SH", "纳指生物科技ETF", "海外", "美股生物科技"),
    EtfPoolItem("513520.SH", "日经ETF", "海外", "日本"),
    EtfPoolItem("513030.SH", "德国ETF", "海外", "德国"),
    EtfPoolItem("520830.SH", "沙特ETF", "海外", "沙特"),
    # ── 港股 ──
    EtfPoolItem("513090.SH", "香港证券", "港股", "证券"),
    EtfPoolItem("513120.SH", "HK创新药", "港股", "创新药"),
    EtfPoolItem("513180.SH", "恒指科技", "港股", "科技"),
    EtfPoolItem("513330.SH", "恒生互联", "港股", "互联网"),
    EtfPoolItem("513750.SH", "港股非银", "港股", "非银金融"),
    EtfPoolItem("159605.SZ", "中概互联", "港股", "互联网"),
    EtfPoolItem("513630.SH", "香港红利", "港股", "红利"),
    EtfPoolItem("159323.SZ", "港股通汽车", "港股", "汽车"),
    EtfPoolItem("510900.SH", "恒生中国", "港股", "指数"),
    EtfPoolItem("513970.SH", "恒生消费", "港股", "消费"),
    # ── 行业主题 ──
    EtfPoolItem("159516.SZ", "半导体设备", "行业", "半导体"),
    EtfPoolItem("512480.SH", "半导体", "行业", "半导体"),
    EtfPoolItem("159995.SZ", "芯片ETF", "行业", "半导体"),
    EtfPoolItem("515880.SH", "通信ETF", "行业", "通信"),
    EtfPoolItem("159819.SZ", "人工智能", "行业", "人工智能"),
    EtfPoolItem("159852.SZ", "软件ETF", "行业", "软件"),
    EtfPoolItem("516510.SH", "云计算", "行业", "软件"),
    EtfPoolItem("515400.SH", "大数据ETF", "行业", "软件"),
    EtfPoolItem("159998.SZ", "计算机", "行业", "软件"),
    EtfPoolItem("159206.SZ", "卫星ETF", "行业", "军工"),
    EtfPoolItem("512660.SH", "军工ETF", "行业", "军工"),
    EtfPoolItem("159992.SZ", "创新药", "行业", "医药"),
    EtfPoolItem("159883.SZ", "医疗器械", "行业", "医药"),
    EtfPoolItem("512880.SH", "证券ETF", "行业", "金融"),
    EtfPoolItem("512800.SH", "银行ETF", "行业", "金融"),
    EtfPoolItem("159851.SZ", "金融科技", "行业", "金融"),
    EtfPoolItem("159755.SZ", "电池ETF", "行业", "新能源"),
    EtfPoolItem("159840.SZ", "锂电池", "行业", "新能源"),
    EtfPoolItem("516160.SH", "新能源", "行业", "新能源"),
    EtfPoolItem("515030.SH", "新汽车", "行业", "新能源"),
    EtfPoolItem("515790.SH", "光伏ETF", "行业", "光伏电力"),
    EtfPoolItem("159326.SZ", "电网设备", "行业", "光伏电力"),
    EtfPoolItem("159611.SZ", "电力ETF", "行业", "光伏电力"),
    EtfPoolItem("159870.SZ", "化工ETF", "行业", "资源"),
    EtfPoolItem("512400.SH", "有色ETF", "行业", "资源"),
    EtfPoolItem("561360.SH", "石油ETF", "行业", "资源"),
    EtfPoolItem("515220.SH", "煤炭ETF", "行业", "煤炭钢铁"),
    EtfPoolItem("515210.SH", "钢铁ETF", "行业", "煤炭钢铁"),
    EtfPoolItem("512200.SH", "地产ETF", "行业", "煤炭钢铁"),
    EtfPoolItem("512690.SH", "酒ETF", "行业", "消费"),
    EtfPoolItem("159928.SZ", "消费ETF", "行业", "消费"),
    EtfPoolItem("515170.SH", "食品饮料", "行业", "消费"),
    EtfPoolItem("159766.SZ", "旅游ETF", "行业", "消费"),
    EtfPoolItem("159825.SZ", "农业ETF", "行业", "消费"),
    EtfPoolItem("512890.SH", "红利低波", "行业", "红利"),
    EtfPoolItem("517520.SH", "黄金股", "行业", "红利"),
    EtfPoolItem("562500.SH", "机器人", "行业", "高端制造"),
    EtfPoolItem("159732.SZ", "消费电子", "行业", "高端制造"),
    EtfPoolItem("159667.SZ", "工业母机", "行业", "高端制造"),
    EtfPoolItem("159869.SZ", "游戏ETF", "行业", "传媒"),
    EtfPoolItem("512980.SH", "传媒ETF", "行业", "传媒"),
    EtfPoolItem("516190.SH", "文娱ETF", "行业", "传媒"),
    EtfPoolItem("513360.SH", "教育ETF", "行业", "传媒"),
)

ETF_POOL_CODES: tuple[str, ...] = tuple(item.ts_code for item in ETF_POOL)
