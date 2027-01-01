export interface BacktestForm {
  start_date: string;
  end_date: string;
  initial_capital: number;
  commission_bps: number;
  stamp_duty_sell_bps: number;
  slippage_bps: number;
  risk_free_rate: number;
  benchmark_code: string;
}

export interface Metrics {
  observations: number;
  cumulative_return_pct: number | null;
  annualized_return_pct: number | null;
  annualized_volatility_pct: number | null;
  max_drawdown_pct: number;
  max_drawdown_underwater_observations: number;
  max_drawdown_duration_observations?: number;
  sharpe_ratio: number | null;
  sortino_ratio: number | null;
  calmar_ratio: number | null;
  daily_win_rate_pct?: number | null;
  daily_profit_loss_ratio?: number | null;
  alpha_annual_pct?: number | null;
  beta?: number | null;
  weekly_win_rate_pct: number | null;
  best_week_return_pct: number | null;
  worst_week_return_pct: number | null;
  weekly_observations: number;
  trade_count: number;
  turnover_total_pct?: number;
  turnover_annual_x?: number;
  order_count?: number;
  rejected_order_count?: number;
  excess_cumulative_return_pct: number | null;
  benchmark: Metrics | null;
}

export interface EquityPoint {
  date: string;
  equity: number;
  cash: number;
  holdings_value: number;
  benchmark_equity: number | null;
}

export interface TradeRow {
  date: string;
  ts_code: string;
  name?: string;
  industry?: string;
  side: "BUY" | "SELL";
  price: number;
  quantity: number;
  amount: number;
  cost: number;
  commission?: number;
  tax?: number;
  pnl?: number;
  order_id?: number;
  trade_id?: number;
  reason: string;
}

export interface OrderRow {
  order_id: number;
  time: string;
  ts_code: string;
  side: "buy" | "sell";
  amount: number;
  price: number | null;
  filled: number;
  status: string;
  reason: string;
  style: string;
  limit_price: number | null;
}

export interface OpenPosition {
  ts_code: string;
  name: string;
  industry: string;
  units: number;
  last_mark: number;
}

export interface BacktestResult {
  status: string;
  strategy: string;
  request: Record<string, unknown>;
  run_id?: number;
  strategy_id?: number;
  strategy_name?: string;
  strategy_version_id?: number;
  version_no?: number;
  version_change_note?: string;
  run_created_at?: string;
  run_finished_at?: string;
  duration_ms?: number;
  backtest_start: string;
  backtest_end: string;
  metrics: Metrics;
  equity_curve: EquityPoint[];
  trades: TradeRow[];
  orders?: OrderRow[];
  open_positions: OpenPosition[];
  assumptions: string[];
  logs?: string[];
}

export interface StrategyVersionSummary {
  version_id: number;
  strategy_id: number;
  version_no: number;
  code_sha256: string;
  change_note: string;
  source: "manual" | "agent";
  sdk_version: string;
  created_at: string;
}

export interface StrategyVersionDetail extends StrategyVersionSummary {
  code: string;
}

export interface RunSummary {
  run_id: number;
  strategy_id: number;
  strategy_name: string;
  strategy_version_id: number;
  version_no: number | null;
  status: "running" | "success" | "failed";
  engine_version: string;
  start_date: string;
  end_date: string;
  data_start: string | null;
  data_end: string | null;
  initial_capital: number;
  metrics: Partial<Metrics> | null;
  error_message: string | null;
  duration_ms: number | null;
  total_days: number | null;
  processed_days: number;
  current_date: string | null;
  progress_pct: number;
  progress_message: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface StrategySummary {
  id: number;
  name: string;
  description: string;
  tags: string[];
  status: "active" | "archived";
  version_count: number;
  backtest_count: number;
  latest_version: StrategyVersionSummary | null;
  last_run: RunSummary | null;
  created_at: string;
  updated_at: string;
}

export interface StrategyDetail extends StrategySummary {
  latest_version: StrategyVersionDetail | null;
}

export interface ListResponse<T> {
  count: number;
  items: T[];
}
