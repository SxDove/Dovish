# 聚宽API文档

> 来源：https://www.joinquant.com/help/api/help?name=api
> 更新时间：2026年9月

---

## 目录

- [开始写策略](#开始写策略)
- [策略引擎介绍](#策略引擎介绍)
- [策略API介绍](#策略api介绍)
- [归因分析说明](#归因分析说明)
- [策略示例](#策略示例)

---

## 开始写策略

### 简单但是完整的策略

```python
def initialize(context):
    # 定义一个全局变量, 保存要操作的股票
    g.security = '000001.XSHE'
    # 运行函数
    run_daily(market_open, time='every_bar')

def market_open(context):
    if g.security not in context.portfolio.positions:
        order(g.security, 1000)
    else:
        order(g.security, -800)
```

一个完整策略只需要两步:
1. 设置初始化函数: initialize
2. 实现一个函数, 来根据历史数据调整仓位

### 实用的策略

```python
# 导入聚宽函数库
import jqdata

# 初始化函数，设定要操作的股票、基准等等
def initialize(context):
    g.security = '000001.XSHE'
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    run_daily(market_open, time='every_bar')

def market_open(context):
    security = g.security
    close_data = attribute_history(security, 5, '1d', ['close'])
    MA5 = close_data['close'].mean()
    current_price = close_data['close'][-1]
    cash = context.portfolio.available_cash

    if current_price > 1.01*MA5:
        order_value(security, cash)
        log.info("Buying %s" % (security))
    elif current_price < MA5 and context.portfolio.positions[security].closeable_amount > 0:
        order_target(security, 0)
        log.info("Selling %s" % (security))
    record(stock_price=current_price)
```

---

## 策略引擎介绍

### 安全

- 全程https传输
- 策略加密存储
- 进程隔离执行
- 限制cpu、内存、堆栈
- 网络带宽限制（下载500Kbps，上传10Kbps）
- 超时机制（handle_data超过30分钟停止）

### 数据

- **股票数据**：2005年以来所有A股行情、财务、基本信息、融资融券
- **基金数据**：600+交易所上市基金（ETF、LOF、分级A/B、货币基金）
- **金融期货数据**：中金所所有金融期货
- **股票指数**：近600种指数
- **行业板块**：按行业选股
- **概念板块**：按概念选股

**数据特点**：
- 所有行情数据已处理前复权
- 当日数据T+1的00:01更新
- K线数据为后对齐，标识结束时间
- 一分钟K线从09:31开始，有15:00，共240根

### 运行频率

支持天、分钟、tick频率

**Bar概念**：
- 分钟Bar：一分钟内的Tick序列
- 日线Bar：一天内的分钟序列

**频率详解**：
- **天**：每根日线Bar运行一次
- **分钟**：每根分钟Bar运行一次
- **Tick**：每个Tick运行一次

### 运行时间

**开盘前(9:00)**：
- `run_monthly/run_weekly/run_daily` 中指定 `time='09:00'`
- `before_trading_start`

**盘中运行**：
- `run_monthly/run_weekly/run_daily` 指定交易时间
- `handle_data`
  - 按日：9:30:00运行
  - 按分钟：每分钟第一秒运行，每天240次

**收盘后(15:00后半小时内)**：
- `run_monthly/run_weekly/run_daily` 指定 `time='15:30'`
- `after_trading_end`

**注意事项**：
- 建议设置具体时间（如 `time='9:30'`）
- `run_xxx` 和 `handle_data` 不要同时使用
- 可以写多个 `run_xxx` 函数

### 订单处理

**委托到成交流程**：
订单创建 → 订单检查 → 报单 → 确认委托 → 撮合

**撮合逻辑**：

| 运行频率 | 委托类型 | 关闭盘口撮合 | 启用盘口撮合 |
|---------|---------|-------------|-------------|
| 天 | 市价单 | 按最新价+滑点 | 按盘口撮合 |
| 天 | 限价单 | 尝试最新价+滑点，挂单按分钟Bar | 按盘口撮合，挂单按分钟Bar |
| 分钟 | 市价单 | 按最新价+滑点 | 按盘口撮合 |
| 分钟 | 限价单 | 尝试最新价+滑点，挂单按分钟Bar | 按盘口撮合，挂单按分钟Bar |
| tick | 市价单 | 按最新价+滑点 | 按盘口撮合 |
| tick | 限价单 | 尝试最新价+滑点，挂单按tick | 按盘口撮合，挂单按tick |

**成交量限制**：
- 回测：不超过当日总成交量 × `order_volume_ratio`
- 模拟交易：全部成交

### 拆分合并与分红

**传统前复权模式**：使用前复权处理历史价格

**真实价格（动态复权）模式**：按历史情况处理账户

**股息红利税计算**：
- 持有超过1年：免税
- 持有1个月以内：补交20%
- 持有1个月至1年：补交10%
- 回测统一按20%计算

### 滑点

使用 `set_slippage` 设置滑点，模拟真实市场偏差

### 交易税费

**券商手续费**：默认万分之三（0.03%），最少5元

**印花税**：卖方单边千分之一（0.1%）

### 风险指标

| 名称 | 描述 |
|-----|------|
| Total Returns | 策略收益 |
| Total Annualized Returns | 策略年化收益 |
| Alpha | 阿尔法 |
| Beta | 贝塔 |
| Sharpe | 夏普比率 |
| Sortino | 索提诺比率 |
| Information Ratio | 信息比率 |
| Algorithm Volatility | 策略波动率 |
| Benchmark Volatility | 基准波动率 |
| Max Drawdown | 最大回撤 |
| Downside Risk | 下行波动率 |
| 胜率 | 胜率(%) |
| 日胜率 | 日胜率(%) |
| 盈亏比 | 盈亏比 |

**注意**：风险指标每天17:00更新一次

### 回测环境

- 支持Python2.7和Python3.6（默认3.6）
- 支持所有Python标准库和部分第三方库

### 模拟盘注意事项

- 模拟盘有10s系统延迟
- 检查开盘到下单时刻的累积成交量
- 每天运行结束后保存状态，第二天恢复
- 序列化状态不超过30M
- 每个函数运行时间不超过1800s
- 进程内存不超过3G

---

## 策略API介绍

### 注意事项

- 带"♠"标识的API是"回测环境/模拟"专用
- 所有价格单位是元
- 时间都是北京时间（UTC+8）
- 每日下单最大数量10000笔

### 策略设置函数

#### set_benchmark - 设置基准

```python
set_benchmark(benchmark)
```

设置策略的比较基准。

**参数**：
- `benchmark`: 基准代码，如'000300.XSHG'(沪深300)

**示例**：
```python
def initialize(context):
    set_benchmark('000300.XSHG')  # 设置沪深300为基准
```

#### set_order_cost - 设置佣金/印花税

```python
set_order_cost(order_cost, type='stock')
```

设置交易费用。

**参数**：
- `order_cost`: OrderCost对象
  - `open_commission`: 买入佣金，默认万分之三
  - `close_commission`: 卖出佣金，默认万分之三
  - `close_tax`: 印花税，默认千分之一
  - `min_commission`: 最低佣金，默认5元
- `type`: 类型，'stock'(股票), 'fund'(基金), 'index_futures'(股指期货)

**示例**：
```python
def initialize(context):
    set_order_cost(OrderCost(
        open_commission=0.0003,  # 买入佣金万分之三
        close_commission=0.0003, # 卖出佣金万分之三
        close_tax=0.001,         # 印花税千分之一
        min_commission=5         # 最低佣金5元
    ), type='stock')
```

#### set_slippage - 设置滑点

```python
set_slippage(slippage)
```

设置滑点。

**参数**：
- `slippage`: 滑点对象
  - `PriceRelatedSlippage(ratio)`: 按比例设置滑点
  - `FixedSlippage(value)`: 按固定值设置滑点

**示例**：
```python
def initialize(context):
    set_slippage(PriceRelatedSlippage(0.002))  # 设置0.2%的滑点
```

#### use_real_price - 设置动态复权模式

```python
use_real_price(use_real_price)
```

设置是否使用真实价格（动态复权）模式。

**参数**：
- `use_real_price`: bool值，True使用真实价格，False使用前复权价格

**示例**：
```python
def initialize(context):
    set_option('use_real_price', True)  # 开启真实价格模式
```

#### order_volume_ratio - 设置成交量比例

```python
set_option('order_volume_ratio', ratio)
```

设置每日最大的成交量比例。

**参数**：
- `ratio`: float，成交量比例，如0.25表示下单成交量不超过本日成交量的25%

**返回**：None

**注意**：
- 该设置仅限制每个订单的成交量
- 可以通过多次下单来超过该限制，但不建议这样做
- 该设置在回测和模拟交易中都生效

**示例**：
```python
def initialize(context):
    # 设置每日最大成交量为当日成交量的25%
    set_option('order_volume_ratio', 0.25)
    
    # 设置每日最大成交量为当日成交量的10%
    set_option('order_volume_ratio', 0.1)
```

#### match_with_order_book - 设置是否开启盘口撮合模式

```python
set_option('match_with_order_book', value)
```

设置是否开启盘口撮合模式，此选项只对模拟盘生效，默认关闭。

**参数**：
- `value`: bool
  - `True`: 开启，使用盘口进行撮合
  - `False`: 关闭，使用Bar进行撮合

**返回**：None

**注意**：
- 开启盘口撮合后，根据对手盘盘口进行撮合
- 优先从一档（买一/卖一）开始撮合，根据成交量算出加权均价
- 盘口撮合不限制成交量
- 若无盘口数据，使用未启用盘口撮合时的逻辑尝试进行撮合

**示例**：
```python
def initialize(context):
    # 开启盘口撮合模式
    set_option('match_with_order_book', True)
    
    # 关闭盘口撮合模式（默认）
    set_option('match_with_order_book', False)
```

#### set_universe - 设定股票池

```python
set_universe(security_list)
```

设置或者更新此策略要操作的股票池context.universe。

**参数**：
- `security_list`: list，股票代码列表

**返回**：None

**注意**：
- 该函数现在只用于设定history函数的默认security_list
- 除此之外并无其他用处

**示例**：
```python
def initialize(context):
    # 设置股票池
    set_universe(['000001.XSHE', '600000.XSHG', '000002.XSHE'])
    
    # 设置沪深300为股票池
    stocks = get_index_stocks('000300.XSHG')
    set_universe(stocks)
```

#### disable_cache - 关闭缓存

```python
disable_cache()
```

关闭缓存机制。

**参数**：无

**返回**：None

**注意**：
- 在默认情况下系统启用了缓存以加快运行速度
- 在策略内存占用较大时容易超过设置的内存上限而触发系统杀死进程
- 若用户反复出现策略因内存占用超限而被终止的情况，可以考虑在initialize函数中调用disable_cache来关闭缓存机制
- 关闭缓存后会导致策略运行速度明显下降

**示例**：
```python
def initialize(context):
    # 关闭缓存
    disable_cache()
```

#### avoid_future_data - 设置是否开启避免未来数据模式

```python
set_option("avoid_future_data", value)
```

设置回测是否开启避免未来数据模式，默认关闭。

**参数**：
- `value`: bool
  - `True`: 开启，系统会提示或者处理未来数据
  - `False`: 关闭，回测可能带入未来数据

**返回**：None

**注意**：
- 开启此功能后，如果用户在策略中调用API的过程中，尝试通过API获取未来数据，就会抛出FutureDataError
- avoid_future_data只是帮助大家在写策略过程中，避免一些常见引入未来数据的问题
- avoid_future_data不是万能的，不是包含所有检测未来数据的方法
- 写策略过程中，如果引入外部数据（自己本地数据、连网获取数据等）也有可能带入未来数据，这些使用avoid_future_data是检测不到的

**示例**：
```python
def initialize(context):
    # 开启避免未来数据模式
    set_option("avoid_future_data", True)
```

#### 其他实验性设置项

```python
# T+0模式，A股买入后可以立刻卖出
set_option("t0_mode", True)

# 总是撮合市价单，支持在非交易时间下市价单，按照最新的数据立即撮合
set_option("always_match_market_order", True)

# 强制撮合，仅支持限价单。使用限价单进行委托时将不对委托价格和成交数量进行任何检查而直接成交
set_option("match_by_signal", True)
```

### 策略程序架构♠

#### initialize - 初始化函数

```python
initialize(context)
```

初始化函数，整个策略运行期间只执行一次。

**参数**：
- `context`: Context对象，策略信息总览

**示例**：
```python
def initialize(context):
    g.security = '000001.XSHE'
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_order_cost(OrderCost(close_tax=0.001, open_commission=0.0003, close_commission=0.0003, min_commission=5), type='stock')
    run_daily(market_open, time='every_bar')
```

#### before_trading_start - 开盘前运行

```python
before_trading_start(context)
```

开盘前运行的函数，每天开盘前运行一次。

**参数**：
- `context`: Context对象

**示例**：
```python
def before_trading_start(context):
    g.today_bought_stocks = set()
    g.last_df = history(1, '1d', 'close', g.stocks)
```

#### handle_data - 运行策略

```python
handle_data(context, data)
```

运行策略的函数，根据策略频率运行。

**参数**：
- `context`: Context对象
- `data`: SecurityUnitData对象，包含历史数据

**运行频率**：
- 按日回测：每天运行一次，9:30:00运行
- 按分钟回测：每分钟运行一次，每天240次
- 按tick回测：每个tick运行一次

**示例**：
```python
def handle_data(context, data):
    security = g.security
    close_data = attribute_history(security, 5, '1d', ['close'])
    MA5 = close_data['close'].mean()
    current_price = close_data['close'][-1]
    cash = context.portfolio.available_cash

    if current_price > 1.01 * MA5:
        order_value(security, cash)
    elif current_price < MA5 and context.portfolio.positions[security].closeable_amount > 0:
        order_target(security, 0)
```

#### after_trading_end - 收盘后运行

```python
after_trading_end(context)
```

收盘后运行的函数，每天收盘后运行一次。

**参数**：
- `context`: Context对象

**示例**：
```python
def after_trading_end(context):
    orders = get_open_orders()
    for _order in orders.values():
        cancel_order(_order)
```

#### 定时运行函数

```python
run_daily(func, time='every_bar', reference_security='000300.XSHG')
run_weekly(func, weekday, time='every_bar', reference_security='000300.XSHG')
run_monthly(func, monthday, time='every_bar', reference_security='000300.XSHG')
```

定时运行函数，可以设置在特定时间运行自定义函数。

**参数**：
- `func`: 自定义函数，只能有一个参数context
- `time`: 运行时间，'every_bar'(每根Bar), '09:30', '14:50'等
- `weekday`: 星期几运行(1-7)，仅run_weekly使用
- `monthday`: 每月几号运行(1-31)，仅run_monthly使用
- `reference_security`: 参考标的，用于确定交易时间

**示例**：
```python
def initialize(context):
    # 每分钟运行
    run_daily(func1, time='every_bar')
    # 11:00定时运行
    run_daily(func2, time='11:00')
    # 14:00定时运行
    run_daily(func3, time='14:00')
    # 每月1号运行
    run_monthly(func4, monthday=1, time='9:00')
```

#### 其他策略函数

| 名称 | 描述 |
|-----|------|
| process_initialize | 每次程序启动时运行函数 |
| after_code_changed | 模拟交易更换代码后运行函数 |
| unschedule_all | 取消所有定时运行 |
| on_event | 事件回调函数 |
| on_strategy_end | 策略运行结束时调用 |

### 数据获取函数

**小提示**：
- 在日级策略中可以获取分钟级K线数据，反之亦然
- 取多支标的的数据时，不要获取交易时段不同的标的
- 天、分钟、tick行情里成交量单位是股，复权数据中成交量也是复权后的成交量

#### get_price - 获取历史数据

```python
get_price(security, start_date=None, end_date=None, frequency='daily', fields=None, skip_paused=False, fq='pre', count=None)
```

获取历史数据，可查询多个标的多个数据字段，返回数据格式为DataFrame。

**参数**：
- `security`: 标的代码，可以是单个标的或列表
- `start_date`: 开始日期
- `end_date`: 结束日期
- `frequency`: 频率，'daily'(日线), 'minute'(分钟线), 'tick'
- `fields`: 字段列表，如['open', 'close', 'high', 'low', 'volume', 'money']
- `skip_paused`: 是否跳过停牌日
- `fq`: 复权类型，'pre'(前复权), 'none'(不复权), 'post'(后复权)
- `count`: 数据条数，与start_date二选一

**返回**：DataFrame

**示例**：
```python
# 获取单只股票日线数据
df = get_price('000001.XSHE', start_date='2020-01-01', end_date='2020-12-31')

# 获取多只股票数据
df = get_price(['000001.XSHE', '000002.XSHE'], start_date='2020-01-01', end_date='2020-12-31')

# 获取分钟线数据
df = get_price('000001.XSHE', start_date='2020-01-01', end_date='2020-01-01', frequency='minute')
```

**数据字段**：
- `open`: 开盘价
- `close`: 收盘价
- `high`: 最高价
- `low`: 最低价
- `volume`: 成交量
- `money`: 成交额
- `factor`: 前复权因子
- `high_limit`: 涨停价
- `low_limit`: 跌停价
- `avg`: 平均价
- `pre_close`: 前收盘价
- `paused`: 是否停牌

#### history - 获取历史数据

```python
history(count, unit, field, security_list, df=True, skip_paused=False, fq='pre', include_now=False)
```

获取历史数据，可查询多个标的单个字段，返回数据格式为DataFrame或Dict。

**参数**：
- `count`: 数据条数
- `unit`: 单位，'1d'(日), '1m'(分钟), '5m', '15m', '30m', '60m'
- `field`: 字段，如'close', 'open', 'high', 'low', 'volume', 'money'
- `security_list`: 标的代码列表
- `df`: 返回格式，True返回DataFrame，False返回Dict
- `skip_paused`: 是否跳过停牌日
- `fq`: 复权类型
- `include_now`: 是否包含当前数据

**返回**：DataFrame或Dict

**示例**：
```python
# 获取多只股票的收盘价
df = history(5, '1d', 'close', ['000001.XSHE', '000002.XSHE'])

# 获取单只股票的成交量
df = history(10, '1d', 'volume', '000001.XSHE')
```

#### attribute_history - 获取历史数据

```python
attribute_history(security, count, unit, fields, df=True, skip_paused=False, fq='pre', include_now=False)
```

获取历史数据，可查询单个标的多个字段，返回数据格式为DataFrame或Dict。

**参数**：
- `security`: 标的代码
- `count`: 数据条数
- `unit`: 单位，'1d'(日), '1m'(分钟), '5m', '15m', '30m', '60m'
- `fields`: 字段列表，如['close', 'open', 'high', 'low', 'volume']
- `df`: 返回格式，True返回DataFrame，False返回Dict
- `skip_paused`: 是否跳过停牌日
- `fq`: 复权类型
- `include_now`: 是否包含当前数据

**返回**：DataFrame或Dict

**示例**：
```python
# 获取单只股票的收盘价和成交量
df = attribute_history('000001.XSHE', 5, '1d', ['close', 'volume'])

# 获取单只股票的开盘价
df = attribute_history('000001.XSHE', 10, '1d', ['open'])
```

#### get_bars - 获取历史数据(包含快照数据)

```python
get_bars(security, count, unit='1d', fields=['open','close','high','low','volume','money'], include_now=False)
```

获取历史数据，可查询单个或多个标的多个字段，返回数据格式为numpy.ndarray或DataFrame。

**参数**：
- `security`: 标的代码，可以是单个标的或列表
- `count`: 数据条数
- `unit`: 单位，'1d'(日), '1m'(分钟), '5m', '15m', '30m', '60m'
- `fields`: 字段列表
- `include_now`: 是否包含当前数据

**返回**：numpy.ndarray或DataFrame

**示例**：
```python
# 获取单只股票数据
df = get_bars('000001.XSHE', 5, '1d', ['close', 'volume'])

# 获取多只股票数据
df = get_bars(['000001.XSHE', '000002.XSHE'], 10, '1d', ['close', 'volume'])
```

#### get_fundamentals - 查询财务数据

```python
get_fundamentals(query_object, date=None, statDate=None)
```

查询财务数据。

**参数**：
- `query_object`: query查询对象
- `date`: 查询日期，默认为当前日期
- `statDate`: 财报统计日期

**返回**：DataFrame

**示例**：
```python
# 查询单只股票的财务数据
q = query(valuation).filter(valuation.code == '000001.XSHE')
df = get_fundamentals(q)

# 查询多只股票的财务数据
q = query(valuation).filter(valuation.code.in_(['000001.XSHE', '000002.XSHE']))
df = get_fundamentals(q)

# 查询特定日期的财务数据
q = query(valuation).filter(valuation.code == '000001.XSHE')
df = get_fundamentals(q, date='2020-01-01')

# 查询特定财报期的财务数据
q = query(valuation).filter(valuation.code == '000001.XSHE')
df = get_fundamentals(q, statDate='2020q1')
```

**常用查询对象**：
- `valuation`: 市值、PE、PB等
- `income`: 利润表
- `balance`: 资产负债表
- `cash_flow`: 现金流量表
- `indicator`: 财务指标

#### get_index_stocks - 获取指数成份股

```python
get_index_stocks(index_code, date=None)
```

获取指数成份股。

**参数**：
- `index_code`: 指数代码，如'000300.XSHG'(沪深300)
- `date`: 查询日期，默认为当前日期

**返回**：股票代码列表

**示例**：
```python
# 获取沪深300成份股
stocks = get_index_stocks('000300.XSHG')

# 获取上证50成份股
stocks = get_index_stocks('000016.XSHG')

# 获取中证500成份股
stocks = get_index_stocks('000905.XSHG')

# 获取历史某天的成份股
stocks = get_index_stocks('000300.XSHG', date='2020-01-01')
```

#### get_industry_stocks - 获取行业成份股

```python
get_industry_stocks(industry_code, date=None)
```

获取行业成份股。

**参数**：
- `industry_code`: 行业代码，如'I64'(互联网和相关服务)
- `date`: 查询日期，默认为当前日期

**返回**：股票代码列表

**示例**：
```python
# 获取互联网行业股票
stocks = get_industry_stocks('I64')

# 获取计算机行业股票
stocks = get_industry_stocks('I65')

# 获取银行业股票
stocks = get_industry_stocks('J66')
```

#### get_concept_stocks - 获取概念成份股

```python
get_concept_stocks(concept_code, date=None)
```

获取概念成份股。

**参数**：
- `concept_code`: 概念代码，如'GN001'(新能源)
- `date`: 查询日期，默认为当前日期

**返回**：股票代码列表

**示例**：
```python
# 获取新能源概念股票
stocks = get_concept_stocks('GN001')

# 获取人工智能概念股票
stocks = get_concept_stocks('GN002')
```

#### get_industries - 获取行业列表

```python
get_industries(code=None)
```

获取行业列表。

**参数**：
- `code`: 行业分类代码，如'jq_l1'(聚宽一级行业), 'jq_l2'(聚宽二级行业), 'jq_l3'(聚宽三级行业), 'sw_l1'(申万一级行业), 'sw_l2'(申万二级行业), 'sw_l3'(申万三级行业)

**返回**：DataFrame，包含行业代码和行业名称

**示例**：
```python
# 获取聚宽一级行业列表
df = get_industries('jq_l1')

# 获取申万一级行业列表
df = get_industries('sw_l1')
```

#### get_concepts - 获取概念列表

```python
get_concepts()
```

获取概念列表。

**参数**：无

**返回**：DataFrame，包含概念代码和概念名称

**示例**：
```python
# 获取所有概念列表
df = get_concepts()
```

#### get_current_data - 获取当前时间数据♠

```python
get_current_data(security)
```

获取当前时间数据。

**参数**：
- `security`: 标的代码

**返回**：SecurityUnitData对象

**示例**：
```python
def handle_data(context, data):
    current_data = get_current_data('000001.XSHE')
    print(current_data.last_price)  # 最新价
    print(current_data.paused)  # 是否停牌
```

#### get_current_tick - 获取最新的tick数据♠

```python
get_current_tick(security)
```

获取最新的tick数据。

**参数**：
- `security`: 标的代码

**返回**：tick对象

**示例**：
```python
def handle_tick(context, tick):
    tick_data = get_current_tick('000001.XSHE')
    print(tick_data.current)  # 最新价
    print(tick_data.volume)  # 成交量
```

#### get_extras - 获取期货结算价、股票ST状态等

```python
get_extras(securities, fields, start_date=None, end_date=None, df=True)
```

获取期货结算价、股票ST状态等。

**参数**：
- `securities`: 标的代码或列表
- `fields`: 字段或列表，如'futures_settlement_price', 'is_st'
- `start_date`: 开始日期
- `end_date`: 结束日期
- `df`: 返回格式，True返回DataFrame，False返回Dict

**返回**：DataFrame或Dict

**示例**：
```python
# 获取期货结算价
df = get_extras('IF2001', 'futures_settlement_price', start_date='2020-01-01', end_date='2020-01-10')

# 获取股票ST状态
df = get_extras('000001.XSHE', 'is_st', start_date='2020-01-01', end_date='2020-01-10')
```

#### get_all_trade_days - 获取所有交易日

```python
get_all_trade_days()
```

获取所有交易日。

**参数**：无

**返回**：numpy.ndarray，包含所有交易日的datetime对象

**示例**：
```python
trade_days = get_all_trade_days()
print(len(trade_days))  # 交易日总数
```

#### get_trade_days - 获取指定范围交易日

```python
get_trade_days(start_date=None, end_date=None, count=None)
```

获取指定范围交易日。

**参数**：
- `start_date`: 开始日期
- `end_date`: 结束日期
- `count`: 数据条数，与start_date二选一

**返回**：numpy.ndarray

**示例**：
```python
# 获取指定日期范围的交易日
trade_days = get_trade_days(start_date='2020-01-01', end_date='2020-01-10')

# 获取最近10个交易日
trade_days = get_trade_days(count=10)
```

#### get_money_flow - 获取资金流信息

```python
get_money_flow(security, start_date=None, end_date=None, fields=None, df=True)
```

获取资金流信息。

**参数**：
- `security`: 标的代码或列表
- `start_date`: 开始日期
- `end_date`: 结束日期
- `fields`: 字段列表
- `df`: 返回格式

**返回**：DataFrame或Dict

**示例**：
```python
df = get_money_flow('000001.XSHE', start_date='2020-01-01', end_date='2020-01-10')
```

#### get_all_securities - 获取所有标的信息

```python
get_all_securities(types=[], date=None)
```

获取平台支持的所有股票、基金、指数、期货、期权信息。

**参数**：
- `types`: list，用来过滤securities的类型，可选：'stock', 'fund', 'index', 'futures', 'options', 'etf', 'lof', 'fja', 'fjb', 'open_fund', 'bond_fund', 'stock_fund', 'QDII_fund', 'money_market_fund', 'mixture_fund'
- `date`: 日期，用于获取某日期还在上市的股票信息

**返回**：DataFrame，包含display_name(中文名称), name(缩写), start_date(上市日期), end_date(退市日期), type(类型)

**示例**：
```python
# 获得所有股票列表
stocks = get_all_securities(['stock'])

# 获得所有指数列表
indexs = get_all_securities(['index'])

# 获得所有基金列表
funds = get_all_securities(['fund'])

# 获取所有期货列表
futures = get_all_securities(['futures'])

# 获得etf基金列表
etfs = get_all_securities(['etf'])

# 获得2015年10月10日还在上市的所有股票列表
stocks = get_all_securities(date='2015-10-10')
```

#### get_security_info - 获取单个标的信息

```python
get_security_info(code, date=None)
```

获取股票/基金/指数/期货的信息。

**参数**：
- `code`: 证券代码
- `date`: 查询日期，默认为None，仅支持股票

**返回**：对象，有如下属性：
- `display_name`: 中文名称
- `name`: 缩写简称
- `start_date`: 上市日期
- `end_date`: 退市日期
- `type`: 类型
- `parent`: 分级基金的母基金代码

**示例**：
```python
# 获取000001.XSHE的上市时间
start_date = get_security_info('000001.XSHE').start_date
print(start_date)
```

#### get_industry - 查询股票所属行业

```python
get_industry(security, date=None)
```

查询股票所属行业。

**参数**：
- `security`: 标的代码，字符串或列表
- `date`: 查询日期，默认为None

**返回**：dict，key是标的代码，value包含jq_l1(聚宽一级行业), jq_l2(聚宽二级行业), jq_l3(聚宽三级行业), sw_l1(申万一级行业), sw_l2(申万二级行业), sw_l3(申万三级行业), zjw(证监会行业)

**示例**：
```python
# 查询单只股票所属行业
industry = get_industry('000001.XSHE')
print(industry)

# 查询多只股票所属行业
industry = get_industry(['000001.XSHE', '000002.XSHE'], date='2020-01-01')
print(industry)
```

#### get_concept - 获取股票所属概念板块

```python
get_concept(security, date=None)
```

获取股票所属概念板块。

**参数**：
- `security`: 标的代码或列表
- `date`: 查询日期，默认为None

**返回**：dict，key为标的代码，value包含jq_concept(聚宽概念)列表

**示例**：
```python
# 获取单只股票所属概念
concept = get_concept('000001.XSHE')
print(concept)

# 获取多只股票所属概念
concept = get_concept(['000001.XSHE', '000002.XSHE'], date='2020-01-01')
print(concept)
```

#### get_call_auction - 获取集合竞价时的tick数据

```python
get_call_auction(security, start_date=None, end_date=None, fields=None)
```

获取指定时间区间内集合竞价时的tick数据。

**参数**：
- `security`: 标的代码或列表
- `start_date`: 开始日期
- `end_date`: 结束日期
- `fields`: 字段列表，可选：'time', 'current', 'volume', 'money', 'b1_v'~'b5_v', 'b1_p'~'b5_p', 'a1_v'~'a5_v', 'a1_p'~'a5_p'

**返回**：DataFrame

**示例**：
```python
# 获取单只股票集合竞价数据
df = get_call_auction('000001.XSHE', start_date='2020-01-01', end_date='2020-01-10')

# 获取多只股票集合竞价数据
df = get_call_auction(['000001.XSHE', '000002.XSHE'], start_date='2020-01-01', end_date='2020-01-10', fields=['time', 'current', 'a1_v', 'b1_v'])
```

#### get_trade_day - 根据标的获取指定时刻对应的交易日

```python
get_trade_day(dt)
```

根据标的获取指定时刻对应的交易日。

**参数**：
- `dt`: datetime对象

**返回**：datetime对象

**示例**：
```python
import datetime
trade_day = get_trade_day(datetime.datetime(2020, 1, 1))
print(trade_day)
```

#### get_history_fundamentals - 获取多个季度/年度的历史财务数据

```python
get_history_fundamentals(security, fields, watch_date=None, stat_date=None, count=1, interval='1q', stat_by_year=False)
```

获取多个季度/年度的历史财务数据。

**参数**：
- `security`: 股票代码或列表
- `fields`: 财务数据字段列表
- `watch_date`: 观察日期，返回该日期前发布的报表数据
- `stat_date`: 统计日期，格式如'2019'/'2019q1'/'2018q4'
- `count`: 查询历史的报告期数量
- `interval`: 报告期间隔，'1q'(一季度)或'1y'(一年)
- `stat_by_year`: 是否返回年度数据

**返回**：DataFrame

**示例**：
```python
# 获取多个季度的历史财务数据
df = get_history_fundamentals(['000001.XSHE', '600000.XSHG'], 
                              fields=[balance.cash_equivalents, income.total_operating_revenue], 
                              stat_date='2019q1', count=5, interval='1q')
print(df)
```

#### get_valuation - 获取多个标的在指定交易日范围内的市值表数据

```python
get_valuation(security, start_date=None, end_date=None, fields=None, count=None)
```

获取多个标的在指定交易日范围内的市值表数据。

**参数**：
- `security`: 标的代码或列表
- `start_date`: 开始日期
- `end_date`: 结束日期
- `count`: 往前查询的交易日数量
- `fields`: 字段列表，可选：'capitalization'(总股本), 'circulating_cap'(流通股本), 'market_cap'(总市值), 'circulating_market_cap'(流通市值), 'turnover_ratio'(换手率), 'pe_ratio'(PE TTM), 'pe_ratio_lyr'(PE), 'pb_ratio'(PB), 'ps_ratio'(PS TTM), 'pcf_ratio'(PCF)

**返回**：DataFrame

**示例**：
```python
# 获取单只股票市值数据
df = get_valuation('000001.XSHE', end_date='2020-01-01', count=3, fields=['capitalization', 'market_cap'])

# 获取多只股票市值数据
df = get_valuation(['000001.XSHE', '000002.XSHE'], end_date='2020-01-01', count=3, fields=['capitalization', 'market_cap'])
```

#### get_billboard_list - 获取龙虎榜数据

```python
get_billboard_list(stock_list, start_date, end_date, count)
```

获取指定日期区间内的龙虎榜数据。

**参数**：
- `stock_list`: 股票代码列表，None返回指定日期的所有股票
- `start_date`: 开始日期
- `end_date`: 结束日期
- `count`: 交易日数量

**返回**：DataFrame，包含code, day, direction, abnormal_code, abnormal_name, sales_depart_name, rank, buy_value, buy_rate, sell_value, sell_rate, net_value等字段

**示例**：
```python
# 获取指定日期的龙虎榜数据
df = get_billboard_list(stock_list=None, start_date='2020-01-01', end_date='2020-01-10')

# 获取指定股票的龙虎榜数据
df = get_billboard_list(stock_list=['000001.XSHE'], start_date='2020-01-01', end_date='2020-01-10')
```

#### finance.run_query - 深沪港通股东信息等数据

```python
finance.run_query(query_object)
```

查询深沪港通、股东信息、公司概况等数据。

**参数**：
- `query_object`: query查询对象

**返回**：DataFrame

**示例**：
```python
# 查询万科AH股价格的前10条数据
q = query(finance.STK_AH_PRICE_COMP).filter(finance.STK_AH_PRICE_COMP.a_code=='000002.XSHE').order_by(finance.STK_AH_PRICE_COMP.day).limit(10)
df = finance.run_query(q)

# 查询恒瑞医药的十大股东情况
q = query(finance.STK_SHAREHOLDER_TOP10).filter(finance.STK_SHAREHOLDER_TOP10.code=='600276.XSHG', finance.STK_SHAREHOLDER_TOP10.pub_date>'2015-01-01').limit(10)
df = finance.run_query(q)
```

#### macro.run_query - 获取宏观经济数据

```python
macro.run_query(query_object)
```

查询宏观经济数据。

**参数**：
- `query_object`: query查询对象

**返回**：DataFrame

**示例**：
```python
# 查询分地区农林牧渔业总产值表(季度累计)
q = query(macro.MAC_INDUSTRY_AREA_AGR_OUTPUT_VALUE_QUARTER).limit(10)
df = macro.run_query(q)

# 查询2014年的分地区农林牧渔业总产值表(年度)
q = query(macro.MAC_INDUSTRY_AREA_AGR_OUTPUT_VALUE_YEAR).filter(macro.MAC_INDUSTRY_AREA_AGR_OUTPUT_VALUE_YEAR.stat_year=='2014')
df = macro.run_query(q)
```

#### get_all_factors - 获取聚宽因子库中所有因子信息

```python
get_all_factors()
```

获取聚宽因子库中所有因子信息。

**参数**：无

**返回**：DataFrame，包含factor(因子代码), factor_intro(因子名称), category(因子分类)

**示例**：
```python
from jqfactor import get_all_factors
factors = get_all_factors()
print(factors)
```

#### get_factor_values - 获取因子数据

```python
get_factor_values(securities, factors, start_date, end_date, count)
```

获取质量因子、基础因子、情绪因子、成长因子、风险因子、每股因子等数百个因子数据。

**参数**：
- `securities`: 股票池，单只股票或列表
- `factors`: 因子名称，单个因子或列表
- `start_date`: 开始日期
- `end_date`: 结束日期
- `count`: 截止end_date之前交易日的数量

**返回**：dict，key是因子名称，value是DataFrame

**示例**：
```python
from jqfactor import get_factor_values

# 获取单个因子数据
factor_data = get_factor_values(securities=['000001.XSHE'], factors=['Skewness60'], start_date='2020-01-01', end_date='2020-01-10')
print(factor_data['Skewness60'])

# 获取多个因子数据
factor_data = get_factor_values(securities=['000001.XSHE', '000002.XSHE'], factors=['Skewness60', 'EPS'], start_date='2020-01-01', end_date='2020-01-10')
```

#### get_factor_kanban_values - 获取因子看板列表数据

```python
get_factor_kanban_values(universe='hs300', bt_cycle='month_3', model='long_only', category=['quality','basics','emotion','growth','risk','pershare'], skip_paused=False, commision_slippage=0)
```

获取因子看板列表数据。

**参数**：
- `universe`: 股票池，'hs300', 'zz500', 'zz800', 'zz1000', 'zzqz'
- `bt_cycle`: 测试周期，'month_3', 'year_1', 'year_3', 'year_10'
- `model`: 组合构建模型，'long_only'(纯多头), 'long_short'(多空)
- `category`: 分类列表
- `skip_paused`: 过滤涨停及停牌股
- `commision_slippage`: 手续费及滑点，0(无), 1(3‱佣金+1‰印花税), 2(3‱佣金+1‰印花税+1‰滑点)

**返回**：DataFrame

**示例**：
```python
from jqfactor import get_factor_kanban_values

# 获取沪深300因子看板数据
df = get_factor_kanban_values(universe='hs300', bt_cycle='month_3', model='long_only', category=['quality','basics'])
print(df)
```

#### get_fundamentals_continuously - 查询多日的财务数据

```python
get_fundamentals_continuously(query_object, end_date=None, count=None, panel=True)
```

查询多日的财务数据。

**参数**：
- `query_object`: query查询对象
- `end_date`: 查询日期
- `count`: 获取end_date前count个日期的数据
- `panel`: 返回格式，True返回Panel，False返回DataFrame

**返回**：Panel或DataFrame

**示例**：
```python
# 获取多日的财务数据
q = query(valuation.turnover_ratio, valuation.market_cap, indicator.eps).filter(valuation.code.in_(['000001.XSHE', '600000.XSHG']))
df = get_fundamentals_continuously(q, end_date='2020-01-01', count=5, panel=False)
print(df)
```

#### get_ticks - 获取tick数据

```python
get_ticks(security, start_date=None, end_date=None, fields=None, count=None)
```

获取股票、期货、50ETF期权、股票指数及场内基金的tick数据。

**参数**：
- `security`: 标的代码
- `start_date`: 开始日期
- `end_date`: 结束日期
- `fields`: 字段列表
- `count`: 数据条数

**返回**：DataFrame

**示例**：
```python
# 获取股票tick数据
df = get_ticks('000001.XSHE', start_date='2020-01-01', end_date='2020-01-01')

# 获取期货tick数据
df = get_ticks('IF2001', start_date='2020-01-01', end_date='2020-01-01')
```

### jqlib

| 名称 | 描述 |
|-----|------|
| alpha101 | Alpha 101 因子 |
| alpha191 | Alpha 191 因子 |
| technical_analysis | 技术分析指标 |

### 数据处理函数

| 名称 | 描述 |
|-----|------|
| neutralize | 中性化 |
| winsorize | 去极值 |
| winsorize_med | 中位数去极值 |
| standardlize | 标准化(z-score) |

### 组合优化函数

```python
portfolio_optimizer(date, securities, target, constraints, bounds=[Bound(0.0, 1.0)], default_port_weight_range=[0.0, 1.0], ftol=1e-9, return_none_if_fail=True)
```

**参数**：
- `date`: 优化发生的日期
- `securities`: 股票代码列表
- `target`: 优化目标函数（只能选一个）
- `constraints`: 限制函数
- `bounds`: 边界函数
- `default_port_weight_range`: 组合权重之和的范围，默认[0.0, 1.0]
- `ftol`: 优化函数触发结束的函数值，默认1e-9
- `return_none_if_fail`: 优化失败时返回None或全0权重

**优化模型**：
- MinVariance - 组合风险最小化
- MaxProfit - 组合收益最大化
- MaxSharpeRatio - 组合夏普比率最大化
- MinTrackingError - 追踪误差最小化
- RiskParity - 风险平价
- MaxScore - 组合标的打分最大化
- MinScore - 组合标的打分最小化
- MaxFactorValue - 因子值最大化
- MinFactorValue - 因子值最小化

### 交易函数

**提示**：
- 所有下单函数可以在handle_data中与定时运行函数的time参数为"every_bar"或具体时间点时使用
- 创建订单失败（返回None）的可能原因：股票停牌；标的代码错误、已退市、未上市；账户错误；调整下单手数为0；股票下空单等

#### order - 按股数下单

```python
order(security, amount, style=None, side='long', pindex=0, close_today=False)
```

买卖标的。调用成功后，可以调用get_open_orders取得所有未完成的交易，也可以调用cancel_order取消交易。

**参数**：
- `security`: 标的代码
- `amount`: 交易数量，正数表示买入，负数表示卖出
- `style`: 参见OrderStyle，None代表MarketOrder
- `side`: 'long'/'short'，操作多单还是空单。默认为多单，股票、基金暂不支持开空单
- `pindex`: 在使用set_subportfolios创建了多个仓位时，指定subportfolio的序号，从0开始，默认为0
- `close_today`: 平今字段，仅对上海国际能源中心、上海期货交易所、中金所生效
  - close_today = True: 只平今仓，今仓不足时订单将被废单
  - close_today = False: 优先平昨仓，昨仓不足部分平今仓

**返回**：Order对象或者None，创建订单成功返回Order对象，失败返回None

**示例**：
```python
order('000001.XSHE', 100)  # 下一个市价单
order('000001.XSHE', 100, MarketOrderStyle())  # 下一个市价单
order('688001.XSHG', 100, MarketOrderStyle(10))  # 科创板设置保护价
order('000001.XSHE', 100, LimitOrderStyle(10.0))  # 以10块价格下一个限价单
```

**可能的失败原因**：
- 股票数量经调整后变成0
- 股票停牌
- 股票未上市或者退市
- 股票不存在
- 为股票、基金开了空单
- 选择了不存在的仓位号
- 科创板市价单未指定保护价

**注意**：
- 买入时会根据当前现金限制买入数量
- 卖出时会根据持有股票数量限制卖出数量
- 遵守A股交易规则：每次交易数量只能是100的整数倍，但卖光所有股票时不受此限制（科创板200起可交易200以上的零散股）
- 根据交易所规则，每天结束时会取消所有未完成交易

#### order_target - 目标股数下单

```python
order_target(security, amount, style=None, side='long', pindex=0, close_today=False)
```

买卖标的，使最终标的的数量达到指定的amount。注意使用此接口下单时若指定的标的有未完成的订单，则先前未完成的订单将会被取消。

**参数**：
- `security`: 标的代码
- `amount`: 期望的最终数量
- `style`: 参见OrderStyle，None代表MarketOrder
- `side`: 'long'/'short'，操作多单还是空单。默认为多单，股票、基金暂不支持开空单
- `pindex`: 在使用set_subportfolios创建了多个仓位时，指定subportfolio的序号，从0开始，默认为0
- `close_today`: 平今字段，仅对上海国际能源中心、上海期货交易所、中金所生效

**返回**：Order对象或者None，创建委托成功返回Order对象，失败返回None

**示例**：
```python
order_target('000001.XSHE', 0)  # 卖出平安银行所有股票
order_target('000001.XSHE', 100)  # 买入平安银行所有股票到100股
order_target('688001.XSHG', 100, MarketOrderStyle(10))  # 科创板设置保护价
```

#### order_value - 按价值下单

```python
order_value(security, value, style=None, side='long', pindex=0, close_today=False)
```

买卖价值为value的标的。

**参数**：
- `security`: 股票名字
- `value`: 股票价值，value = 最新价 × 手数 × 保证金率（股票为1） × 乘数（股票为100）
- `style`: 参见OrderStyle，None代表MarketOrder
- `side`: 'long'/'short'，操作多单还是空单。默认为多单，股票、基金暂不支持开空单
- `pindex`: 在使用set_subportfolios创建了多个仓位时，指定subportfolio的序号，从0开始，默认为0
- `close_today`: 平今字段，仅对上海国际能源中心、上海期货交易所、中金所生效

**返回**：Order对象或者None，创建委托成功返回Order对象，失败返回None

**示例**：
```python
order_value('000001.XSHE', -10000)  # 卖出价值为10000元的平安银行股票
order_value('000001.XSHE', 10000)  # 买入价值为10000元的平安银行股票
order_value('688001.XSHG', 100, MarketOrderStyle(10))  # 科创板设置保护价
```

#### order_target_value - 目标价值下单

```python
order_target_value(security, value, style=None, side='long', pindex=0, close_today=False)
```

调整标的仓位到value价值。注意使用此接口下单时若指定的标的有未完成的订单，则先前未完成的订单将会被取消。

**参数**：
- `security`: 标的名字
- `value`: 期望的标的最终价值，value = 最新价 × 手数 × 保证金率（股票为1） × 乘数（股票为100）
- `style`: 参见OrderStyle，None代表MarketOrder
- `side`: 'long'/'short'，操作多单还是空单。默认为多单
- `pindex`: 在使用set_subportfolios创建了多个仓位时，指定subportfolio的序号，从0开始，默认为0
- `close_today`: 平今字段，仅对上海国际能源中心、上海期货交易所、中金所生效

**返回**：Order对象或者None，创建委托成功返回Order对象，失败返回None

**示例**：
```python
order_target_value('000001.XSHE', 0)  # 卖出平安银行所有股票
order_target_value('000001.XSHE', 10000)  # 调整平安银行股票仓位到10000元价值
order_target_value('688001.XSHG', 100, MarketOrderStyle(10))  # 科创板设置保护价
```

#### cancel_order - 撤单

```python
cancel_order(order)
```

取消订单。

**参数**：
- `order`: Order对象或者order_id

**返回**：Order对象或者None，取消委托成功返回Order对象，委托不存在返回None

**示例**：
```python
def after_trading_end(context):
    orders = get_open_orders()
    for _order in orders.values():
        cancel_order(_order)
```

#### get_open_orders - 获取未完成订单

```python
get_open_orders()
```

获得当天的所有未完成的订单。

**参数**：无

**返回**：返回一个dict，key是order_id，value是Order对象

**示例**：
```python
def after_trading_end(context):
    orders = get_open_orders()
    for _order in orders.values():
        log.info(_order.order_id)
```

#### get_orders - 获取订单信息

```python
get_orders(order_id=None, security=None, status=None)
```

获取当天的所有订单。

**参数**：
- `order_id`: 订单id
- `security`: 标的代码，可以用来查询指定标的的所有订单
- `status`: OrderStatus，查询特定订单状态的所有订单

**返回**：返回一个dict，key是order_id，value是Order对象

**示例**：
```python
def after_trading_end(context):
    orders = get_orders()
    for _order in orders.values():
        log.info(_order.order_id)
    
    # 根据订单id查询订单
    get_orders(order_id='1517627499')
```

#### get_trades - 获取成交信息

```python
get_trades(order_id=None)
```

获取当天的所有成交信息。

**参数**：
- `order_id`: 订单id，可选。如果指定，则返回该订单的所有成交记录；如果不指定，返回当天所有成交记录。

**返回**：dict，key是trade_id，value是Trade对象

**Trade对象属性**：
- `time`: 交易时间，datetime对象
- `security`: 标的代码
- `amount`: 交易数量
- `price`: 交易价格
- `trade_id`: 交易记录id
- `order_id`: 对应的订单id

**示例**：
```python
# 获取当天所有成交信息
trades = get_trades()
for trade_id, trade in trades.items():
    print(f"交易时间：{trade.time}")
    print(f"标的代码：{trade.security}")
    print(f"交易数量：{trade.amount}")
    print(f"交易价格：{trade.price}")
    print(f"订单ID：{trade.order_id}")

# 获取指定订单的成交信息
order_obj = order('000001.XSHE', 100)
if order_obj:
    trades = get_trades(order_obj.order_id)
    for trade_id, trade in trades.items():
        print(f"成交价格：{trade.price}")
        print(f"成交数量：{trade.amount}")
```

#### inout_cash - 账户出入金

```python
inout_cash(cash)
```

账户出入金操作。

**参数**：
- `cash`: 出入金金额。正数表示入金，负数表示出金。

**返回**：None

**注意**：
- 入金后账户可用现金增加
- 出金后账户可用现金减少
- 出金金额不能超过账户可用现金

**示例**：
```python
# 入金10000元
inout_cash(10000)

# 出金5000元
inout_cash(-5000)
```

#### batch_submit_orders - 篮子下单

```python
batch_submit_orders(order_params)
```

篮子下单，可以同时下单多只股票。

**参数**：
- `order_params`: list，每个元素是一个dict，包含以下字段：
  - `security`: 标的代码
  - `amount`: 交易数量
  - `style`: OrderStyle对象，可选
  - `side`: 'long'/'short'，可选
  - `pindex`: 子账户序号，可选
  - `close_today`: 平今字段，可选

**返回**：list，包含Order对象或None

**示例**：
```python
# 篮子下单
order_params = [
    {'security': '000001.XSHE', 'amount': 100},
    {'security': '000002.XSHE', 'amount': 200},
    {'security': '600000.XSHG', 'amount': 300}
]
orders = batch_submit_orders(order_params)
for order_obj in orders:
    if order_obj:
        print(f"订单ID：{order_obj.order_id}")
        print(f"标的代码：{order_obj.security}")
        print(f"下单数量：{order_obj.amount}")
    else:
        print("下单失败")
```

#### batch_cancel_orders - 篮子撤单

```python
batch_cancel_orders(order_list)
```

篮子撤单，可以同时撤销多个订单。

**参数**：
- `order_list`: list，包含Order对象或order_id

**返回**：list，包含Order对象或None

**示例**：
```python
# 获取所有未完成订单
open_orders = get_open_orders()

# 篮子撤单
order_list = list(open_orders.values())
results = batch_cancel_orders(order_list)
for order_obj in results:
    if order_obj:
        print(f"撤单成功：{order_obj.order_id}")
    else:
        print("撤单失败")
```

**订单创建失败原因**：
- 股票停牌
- 标的代码错误、已退市、未上市
- 账户错误
- 调整下单手数为0
- 股票下空单

### 对象♠

#### g - 全局变量对象

全局变量对象，用于在策略的不同函数之间共享数据。

**注意**：
- g中以'__'开头的变量将被忽略，不会被保存
- g中不能序列化的变量不会被保存，重启后会不存在
- 涉及到IO（打开的文件、网络连接、数据库连接）的对象是不能被序列化的

**示例**：
```python
def initialize(context):
    g.security = '000001.XSHE'

def market_open(context):
    if g.security not in context.portfolio.positions:
        order(g.security, 1000)
```

#### Context - 策略信息总览

策略信息总览，包含账户、时间等信息。

**属性**：
- `portfolio`: Portfolio对象，当前投资组合信息
- `current_dt`: datetime对象，当前时间
- `previous_date`: datetime对象，前一个交易日
- `universe`: list，股票池

#### Portfolio - 总账户信息

总账户信息。

**属性**：
- `starting_cash`: 初始资金
- `total_value`: 总资产
- `available_cash`: 可用现金
- `positions`: dict，持仓信息，key是股票代码，value是Position对象
- `returns`: 策略收益
- `annualized_returns`: 策略年化收益
- `positions_value`: 持仓市值
- `locked_cash`: 冻结资金

#### Position - 持仓标的信息

持仓标的信息。

**属性**：
- `security`: 标的代码
- `total_amount`: 总持仓
- `closeable_amount`: 可卖持仓
- `avg_cost`: 持仓成本
- `price`: 最新价
- `value`: 持仓市值
- `float_profit`: 浮动盈亏
- `accrued_profit`: 累计盈亏

#### SecurityUnitData - data对象

data对象，用于获取历史数据。

**属性和方法**：
- `close`: 收盘价
- `open`: 开盘价
- `high`: 最高价
- `low`: 最低价
- `volume`: 成交量
- `money`: 成交额
- `factor`: 前复权因子
- `high_limit`: 涨停价
- `low_limit`: 跌停价
- `avg`: 平均价
- `pre_close`: 前收盘价
- `paused`: 是否停牌
- `returns`: 收益率
- `isnan()`: 数据是否有效
- `mavg(days, field='close')`: 过去days天的平均值
- `vwap(days)`: 过去days天的加权平均值
- `stddev(days)`: 过去days天的标准差

#### tick对象

tick对象，包含tick事件发生时盘面的快照信息。

**属性**：
- `code`: 标的的代码
- `datetime`: tick发生的时间
- `current`: 最新价
- `open`: 当日开盘价
- `high`: 截至到当前时刻的最高价
- `low`: 截至到当前时刻的最低价
- `volume`: 截至到当前时刻的成交量
- `money`: 截至到当前时刻的成交额
- `position`: 截至到当前时刻的持仓量（仅期货）
- `a1_v ~ a5_v`: 卖一量到卖五量（期货只有卖一量）
- `a1_p ~ a5_p`: 卖一价到卖五价（期货只有卖一价）
- `b1_v ~ b5_v`: 买一量到买五量（期货只有买一量）
- `b1_p ~ b5_p`: 买一价到买五价（期货只有买一价）

#### Trade对象

订单的一次交易记录，一个订单可能分多次交易。

**属性**：
- `time`: 交易时间，datetime对象
- `security`: 标的代码
- `amount`: 交易数量
- `price`: 交易价格
- `trade_id`: 交易记录id
- `order_id`: 对应的订单id

**示例**：
```python
trades = get_trades()
for _trade in trades.values():
    print('成交记录：' + str(_trade))
    print('交易时间：{0}'.format(_trade.time))
    print('对应的订单id：{0}'.format(_trade.order_id))
```

#### Order对象

买卖订单信息。

**属性**：
- `status`: 状态，一个OrderStatus值
- `add_time`: 订单添加时间，datetime对象
- `is_buy`: bool值，买还是卖
- `amount`: 下单数量，不管是买还是卖，都是正数
- `filled`: 已经成交的股票数量，正数
- `security`: 股票代码
- `order_id`: 订单ID
- `price`: 平均成交价格
- `avg_cost`: 卖出时表示下卖单前的此股票的持仓成本，买入时表示此次买入的均价
- `side`: 多/空，'long'/'short'
- `action`: 开/平，'open'/'close'
- `commission`: 交易费用（佣金、税费等）

**示例**：
```python
orders = order('000001.XSHE', 100)
if orders is None:
    print("创建订单失败...")
else:
    print("交易费用单：{0}".format(orders.commission))
    print("是否买单：{0}".format(orders.is_buy))
    print("订单状态：{0}".format(orders.status))
    print("订单平均成交价格：{0}".format(orders.price))
```

**注意**：不可以在策略中保存当天的订单信息到下一个或者之后的交易日使用

#### OrderStatus - 订单状态

订单状态，Enum特性。

**状态值**：
- `new = 8`: 订单新创建未委托，用于盘前/隔夜单，订单在开盘时变为open状态开始撮合
- `open = 0`: 订单未完成，无任何成交
- `filled = 1`: 订单未完成，部分成交
- `canceled = 2`: 订单完成，已撤销，可能有成交
- `rejected = 3`: 订单完成，交易所已拒绝，可能有成交
- `held = 4`: 订单完成，全部成交

**注意**：订单状态数据类型为Enum，判断时可以转为字符串

#### 其他对象

| 名称 | 描述 |
|-----|------|
| SubPortfolio | 子账户信息 |
| OrderStyle | 下单方式（MarketOrderStyle、LimitOrderStyle） |
| Event | 事件对象 |

### 其他函数

#### record - 画图函数♠

```python
record(**kwargs)
```

记录数据并画图，在回测结果页面显示。

**参数**：
- `**kwargs`: 关键字参数，key为图表名称，value为数值

**示例**：
```python
def handle_data(context, data):
    current_price = data['000001.XSHE'].close
    record(stock_price=current_price)  # 记录股价
    record(ma5=MA5)  # 记录5日均线
```

#### send_message - 发送自定义消息♠

```python
send_message(title, content, msg_type='text')
```

发送自定义消息，可以在回测或模拟交易中发送消息通知。

**参数**：
- `title`: 消息标题
- `content`: 消息内容
- `msg_type`: 消息类型，'text'(文本), 'image'(图片)

**示例**：
```python
def after_trading_end(context):
    send_message('交易结束', '今日交易已完成')
```

#### log - 日志log信息

```python
log.info(msg)
log.debug(msg)
log.warn(msg)
log.error(msg)
```

打印日志信息。

**参数**：
- `msg`: 日志消息

**示例**：
```python
def handle_data(context, data):
    log.info("开始执行策略")
    log.debug("当前价格: %s" % current_price)
    log.warn("现金不足")
    log.error("下单失败")
```

#### write_file - 写入文件

```python
write_file(path, data)
```

将回测或模拟交易数据写入到投资研究文件中。

**参数**：
- `path`: 文件路径
- `data`: 要写入的数据

**示例**：
```python
def after_trading_end(context):
    write_file('data/portfolio.csv', str(context.portfolio.total_value))
```

#### read_file - 读取文件

```python
read_file(path)
```

在回测或者模拟交易中读取研究中的文件。

**参数**：
- `path`: 文件路径

**返回**：文件内容

**示例**：
```python
def initialize(context):
    g.config = read_file('config.json')
```

#### 其他函数

| 名称 | 描述 |
|-----|------|
| create_backtest | 通过策略ID从研究中创建回测 |
| get_backtest | 研究中获取回测与模拟交易信息 |
| normalize_code | 股票代码格式转换 |
| enable_profile♠ | 性能分析 |

### 策略组合操作

#### set_subportfolios - 初始化策略子账户

```python
set_subportfolios(subportfolios)
```

初始化策略子账户，用于多账户操作。

**参数**：
- `subportfolios`: list，包含SubPortfolioConfig对象

**SubPortfolioConfig参数**：
- `cash`: 初始资金
- `type`: 账户类型
  - `'stock'`: 股票账户（默认）
  - `'fund'`: 基金账户
  - `'index_futures'`: 股指期货账户
  - `'futures'`: 期货账户
  - `'stock_margin'`: 融资融券账户

**返回**：None

**示例**：
```python
def initialize(context):
    # 获取初始资金
    init_cash = context.portfolio.starting_cash
    
    # 设置单个账户
    set_subportfolios([SubPortfolioConfig(cash=init_cash, type='stock')])
    
    # 设置多个账户（股票+期货）
    init_cash_stock = init_cash * 0.7  # 70%资金用于股票
    init_cash_futures = init_cash * 0.3  # 30%资金用于期货
    set_subportfolios([
        SubPortfolioConfig(cash=init_cash_stock, type='stock'),
        SubPortfolioConfig(cash=init_cash_futures, type='futures')
    ])
    
    # 设置多个账户（股票+股指期货+融资融券）
    init_cash_each = init_cash / 3
    set_subportfolios([
        SubPortfolioConfig(cash=init_cash_each, type='stock'),
        SubPortfolioConfig(cash=init_cash_each, type='index_futures'),
        SubPortfolioConfig(cash=init_cash_each, type='stock_margin')
    ])
```

#### SubPortfolio - 子账户信息

子账户信息对象，包含子账户的资产和持仓信息。

**属性**：
- `starting_cash`: 初始资金
- `total_value`: 总资产
- `available_cash`: 可用现金
- `positions`: dict，持仓信息，key是股票代码，value是Position对象
- `returns`: 收益率
- `annualized_returns`: 年化收益率
- `positions_value`: 持仓市值
- `locked_cash`: 冻结资金
- `type`: 账户类型

**访问方式**：
```python
# 访问第一个子账户
subportfolio_0 = context.subportfolios[0]

# 访问第二个子账户
subportfolio_1 = context.subportfolios[1]

# 获取子账户总资产
total_value = context.subportfolios[0].total_value

# 获取子账户可用现金
available_cash = context.subportfolios[0].available_cash

# 获取子账户持仓
positions = context.subportfolios[0].positions
```

#### transfer_cash - 账户间转移资金

```python
transfer_cash(source, target, cash)
```

在子账户之间转移资金。

**参数**：
- `source`: 源子账户序号（从0开始）
- `target`: 目标子账户序号（从0开始）
- `cash`: 转移金额，正数

**返回**：None

**注意**：
- 转移金额不能超过源子账户的可用现金
- 转移后源子账户可用现金减少，目标子账户可用现金增加

**示例**：
```python
def initialize(context):
    # 设置两个子账户
    init_cash = context.portfolio.starting_cash
    set_subportfolios([
        SubPortfolioConfig(cash=init_cash * 0.5, type='stock'),
        SubPortfolioConfig(cash=init_cash * 0.5, type='futures')
    ])

def handle_data(context, data):
    # 从股票账户转移10000元到期货账户
    transfer_cash(0, 1, 10000)
    
    # 查看转移后的资金
    print(f"股票账户可用现金：{context.subportfolios[0].available_cash}")
    print(f"期货账户可用现金：{context.subportfolios[1].available_cash}")
```

#### 策略组合操作示例

```python
def initialize(context):
    # 设置股票和期货两个子账户
    init_cash = context.portfolio.starting_cash
    set_subportfolios([
        SubPortfolioConfig(cash=init_cash * 0.7, type='stock'),
        SubPortfolioConfig(cash=init_cash * 0.3, type='futures')
    ])
    
    # 设置定时运行
    run_daily(rebalance, time='9:30')

def rebalance(context):
    # 股票账户操作
    stock_sub = context.subportfolios[0]
    if '000001.XSHE' not in stock_sub.positions:
        order('000001.XSHE', 100, pindex=0)  # 在股票账户下单
    
    # 期货账户操作
    futures_sub = context.subportfolios[1]
    order('IF2001', 1, pindex=1)  # 在期货账户下单
    
    # 账户间资金转移
    if stock_sub.available_cash > 100000:
        transfer_cash(0, 1, 50000)  # 从股票账户转移50000元到期货账户
```

### Tick级策略专用函数

**权限要求**：需要会员或积分兑换

**数据支持**：
- 股票：2017-01-01至今，买五卖五，每3秒
- 期货：2010-01-01至今，买一卖一，每0.5秒
- 场内基金：2019-01-01至今，买五卖五，每3秒
- 指数：2017-01-01至今，每3秒

**专用API**：

| 名称 | 描述 |
|-----|------|
| handle_tick | 策略运行 |
| subscribe | 订阅标的的tick事件 |
| unsubscribe | 取消订阅标的的tick事件 |
| unsubscribe_all | 取消订阅所有tick事件 |

**示例**：

```python
def initialize(context):
    init_cash = context.portfolio.starting_cash
    set_subportfolios([SubPortfolioConfig(cash=init_cash, type='futures')])
    g.code1 = 'RB1909.XSGE'
    run_daily(before_market_open, time='08:30', reference_security='RB9999.XSGE')
    run_daily(after_market_open, time='15:30', reference_security='RB9999.XSGE')

def before_market_open(context):
    subscribe(g.code1, 'tick')

def handle_tick(context, tick):
    tick_data = get_current_tick(g.code1)
    print(tick_data)

def after_market_close(context):
    unsubscribe_all()
```

### 融资融券专用函数

**初始化**：

```python
def initialize(context):
    init_cash = context.portfolio.starting_cash 
    set_subportfolios([SubPortfolioConfig(cash=init_cash, type='stock_margin')])
```

**专用API**：

| 名称 | 描述 |
|-----|------|
| margincash_interest_rate | 设置融资利率 |
| margincash_margin_rate | 设置融资保证金比率 |
| marginsec_interest_rate | 设置融券利率 |
| marginsec_margin_rate | 设置融券保证金比率 |
| margincash_open | 融资买入 |
| margincash_close | 卖券还款 |
| margincash_direct_refund | 直接还款 |
| marginsec_open | 融券卖出 |
| marginsec_close | 买券还券 |
| marginsec_direct_refund | 直接还券 |
| get_margincash_stocks | 获取融资标的列表 |
| get_marginsec_stocks | 获取融券标的列表 |
| get_mtss | 获取融资融券信息 |

### 期货策略专用函数

**初始化**：

```python
def initialize(context):
    init_cash = context.portfolio.starting_cash 
    set_subportfolios([SubPortfolioConfig(cash=init_cash, type='futures')])
    run_daily(market_open, time='every_bar', reference_security='CU9999.XSGE')
```

**专用API**：

| 名称 | 描述 |
|-----|------|
| get_dominant_future | 获取主力合约对应的标的 |
| get_future_contracts | 期货可交易合约列表 |
| futures_margin_rate | 设置期货保证金比例 |
| is_dangerous | 期货保证金预警 |
| get_price等 | 获取期货的行情数据 |
| order | 期货按手数下单 |
| order_target | 期货目标手数下单 |
| order_value | 期货按保证金下单 |
| order_target_value | 期货目标保证金下单 |

---

## 归因分析说明

### 净值分析

**收益分析**：
- 累计收益
- 对数轴累计收益
- 日内收益
- 滑点对净值曲线的影响
- 年度收益
- 月度收益时间序列
- 月度收益热力图
- 月度收益频次分布图

**风险指标**：
- 滚动beta指标（6个月和12个月）
- 滚动sharpe指标（6个月时间窗口）
- 前五大回撤区间

**持仓分析**：
- 前10大持仓
- 持仓收益
- 日交易股数
- 日换手率

### Brinson归因

基准：沪深300指数，采用减法超额

**总超额收益** = 主动配置收益 + 标的选择收益 + 交互效应收益

- **主动配置收益**：对大类资产强弱走势判断的能力
- **标的选择收益**：选出高于市场基准收益资产的能力
- **互动收益**：同时受主动配置与标的选择影响的部分

### 因子分析

**Fama-French五因子模型**：

| 因子 | 解释 | 构造方式 | 回归系数解释 |
|-----|------|---------|-------------|
| 市场因子(RM) | 市场走势变化造成的不确定性收益率 | 市场组合收益率-无风险收益率 | βi>0与市场趋势一致 |
| 规模因子(SMB) | 公司规模不同导致的收益率差异 | 小市值组合收益率-大市值组合收益率 | si>0偏好小盘股 |
| 估值因子(HML) | 账面市值比不同导致的收益率差异 | 高账面市值比公司组合-低账面市值比公司组合 | hi>0偏好价值型公司 |
| 盈利因子(RMW) | 盈利水平不同造成的收益率差异 | 高盈利公司组合-低盈利公司组合 | ri>0偏好盈利高的公司 |
| 投资因子(CMA) | 投资水平不同造成的收益率差异 | 投资率低公司组合-投资率高公司组合 | ci>0偏好投资率较低的公司 |

**风险因子**：

| 因子 | 解释 |
|-----|------|
| 市值 | 大盘股和小盘股之间的收益差异 |
| 非线性市值 | 无法由规模因子解释的规模相关收益差异 |
| 杠杆 | 高杠杆股票与低杠杆股票的收益差异 |
| 账面市值比 | 股票估值高低不同产生的收益差异 |
| 成长 | 销售或盈利增长预期不同产生的收益差异 |
| 动量 | 过去半年到一年强势股与弱势股的差异 |
| 盈利能力 | 盈利收益导致的收益差异 |
| 贝塔 | 股票相对于市场的波动敏感程度 |
| 残差波动率 | 剥离市场风险后的波动率高低产生的收益率差异 |
| 流动性 | 股票相对交易活跃度不同产生的收益率差异 |

---

## 策略示例

### 均线策略

当价格高于5日均线平均价格1.05时买入，低于0.95时卖出。

```python
import jqdata

def initialize(context):
    g.security = '000001.XSHE'
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)

def handle_data(context, data):
    security = g.security
    close_data = attribute_history(security, 5, '1d', ['close'])
    MA5 = close_data['close'].mean()
    current_price = close_data['close'][-1]
    cash = context.portfolio.available_cash

    if (current_price > 1.05*MA5) and (cash>0):
        order_value(security, cash)
        log.info("Buying %s" % (security))
    elif current_price < 0.95*MA5 and context.portfolio.positions[security].closeable_amount > 0:
        order_target(security, 0)
        log.info("Selling %s" % (security))
    record(stock_price=current_price)
```

### 多股票持仓示例

当价格高于三天平均价1.005则买入100股，小于0.995则卖出。

```python
import jqdata

def initialize(context):
    g.stocks = ['000001.XSHE','000002.XSHE','000004.XSHE','000005.XSHE']
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)

def handle_data(context, data):
    for security in g.stocks:
        vwap = data[security].vwap(3)
        price = data[security].close
        cash = context.portfolio.available_cash

        if price < vwap * 0.995 and context.portfolio.positions[security].closeable_amount > 0:
            order(security,-100)
            log.info("Selling %s" % (security))
        elif price > vwap * 1.005 and cash > 0:
            order(security,100)
            log.info("Buying %s" % (security))
```

### 多股票追涨策略

当日收盘30分钟内涨幅9.5%~9.9%时买入，第二天开盘卖出。按分钟回测。

```python
import jqdata

def initialize(context):
    set_option('use_real_price', True)
    g.daily_buy_count = 5
    g.stocks = get_industry_stocks('I64') + get_industry_stocks('I65')
    g.stocks = set(g.stocks)
    run_daily(morning_sell_all, '09:30')

def morning_sell_all(context):
    for security in context.portfolio.positions:
        order_target(security, 0)
        log.info("Selling %s" % (security))

def before_trading_start(context):
    g.today_bought_stocks = set()
    g.last_df = history(1,'1d','close',g.stocks)

def handle_data(context, data):
    if context.current_dt.hour < 13:
        return

    if len(g.today_bought_stocks) >= g.daily_buy_count:
        return

    for security in (g.stocks - g.today_bought_stocks):
        price = data[security].close
        last_close = g.last_df[security][0]

        if price/last_close > 1.095 \
                and price/last_close < 1.099 \
                and data[security].high_limit - last_close >= 1.0:
            cash = context.portfolio.available_cash
            need_count = g.daily_buy_count - len(g.today_bought_stocks)
            buy_cash = context.portfolio.available_cash / need_count
            order_value(security, buy_cash)
            g.today_bought_stocks.add(security)
            log.info("Buying %s" % (security))
            if len(g.today_bought_stocks) >= g.daily_buy_count:
                break
```

### 万圣节效应策略

冬季(11月至4月)股市回报通常高于夏季(5月至10月)。

```python
import jqdata

def initialize(context):
    set_option('use_real_price', True)
    g.stocks = ['000001.XSHE','600000.XSHG','600019.XSHG','600028.XSHG','600030.XSHG','600036.XSHG','600519.XSHG','601398.XSHG','601857.XSHG','601988.XSHG']

def handle_data(context, data):
    cash = context.portfolio.available_cash / len(g.stocks)
    hist = history(1,'1d','close',g.stocks)
    for security in g.stocks:
        today = context.current_dt
        current_price = hist[security][0]
        if today.month == 10 and today.day > 15 and cash > current_price and context.portfolio.positions[security].closeable_amount == 0:
            order_value(security, cash)
            log.info("Buying %s" % (security))
        elif today.month == 5 and today.day > 15 and context.portfolio.positions[security].closeable_amount > 0:
            order_target(security, 0)
            log.info("Selling %s" % (security))
```

---

## 附录：常用代码片段

### 初始化模板

```python
import jqdata

def initialize(context):
    # 设置基准
    set_benchmark('000300.XSHG')
    # 开启真实价格模式
    set_option('use_real_price', True)
    # 设置交易费用
    set_order_cost(OrderCost(
        close_tax=0.001,        # 印花税
        open_commission=0.0003, # 买入佣金
        close_commission=0.0003,# 卖出佣金
        min_commission=5        # 最低佣金
    ), type='stock')
    # 设置滑点
    set_slippage(PriceRelatedSlippage(0.002))
```

### 获取数据示例

```python
# 获取单只股票历史数据
df = attribute_history('000001.XSHE', 5, '1d', ['close', 'volume'])

# 获取多只股票历史数据
df = history(5, '1d', 'close', ['000001.XSHE', '000002.XSHE'])

# 获取财务数据
q = query(valuation).filter(valuation.code == '000001.XSHE')
df = get_fundamentals(q)

# 获取指数成分股
stocks = get_index_stocks('000300.XSHG')

# 获取行业成分股
stocks = get_industry_stocks('I64')
```

### 下单示例

```python
# 按股数下单
order('000001.XSHE', 100)

# 按价值下单
order_value('000001.XSHE', 10000)

# 目标股数下单
order_target('000001.XSHE', 1000)

# 目标价值下单
order_target_value('000001.XSHE', 10000)

# 撤单
cancel_order(order_id)

# 获取未完成订单
orders = get_open_orders()
```

---

> 💡 **提示**：更多详细信息请访问聚宽官方API文档：https://www.joinquant.com/help/api/help?name=api
