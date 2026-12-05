export type Health = {
  status: string;
  execution_mode: string;
  live_trading_enabled: boolean;
  live_trading_sealed: boolean;
  testnet: boolean;
  kill_switch: boolean;
  kill_switch_reason: string;
  database: string;
  credentials_configured: boolean;
  market: {
    prices: Record<string, number>;
    last_refresh: string | null;
    last_error: string | null;
  };
  risk: { max_risk_per_trade: number; max_daily_loss: number };
};

export type Candle = {
  open_time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  close_time: number;
};

export type Snapshot = {
  interval: string;
  close: number | null;
  rsi: number | null;
  macd_hist: number | null;
  ema_fast: number | null;
  ema_slow: number | null;
  bb_upper: number | null;
  bb_middle: number | null;
  bb_lower: number | null;
  atr: number | null;
  vwap: number | null;
};

export type Analysis = {
  symbol: string;
  source: string;
  regime: string;
  bias: string;
  action: string;
  signal_reason: string;
  narrative: string;
  snapshots: Snapshot[];
};

export type Account = {
  cash: number;
  equity: number;
  daily_pnl: number;
  daily_pnl_fraction: number;
  realized_pnl: number;
  positions: { symbol: string; quantity: number; avg_price: number; mark: number }[];
};

export type Order = {
  id: number;
  symbol: string;
  side: string;
  quantity: number | null;
  stop_price: number | null;
  mode: string;
  status: string;
  approval_status: string;
  reason: string;
  message: string;
};

export type Trade = {
  id: number;
  symbol: string;
  side: string;
  quantity: number;
  price: number;
  fee: number;
  realized_pnl: number;
  mode: string;
};

export type Backtest = {
  id: number;
  symbol: string;
  interval: string;
  source: string;
  initial_equity: number;
  ending_equity: number;
  total_return: number;
  max_drawdown: number;
  win_rate: number;
  trade_count: number;
  fees_paid: number;
  entries_blocked: number;
  equity_curve: { time: number; equity: number }[];
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  const body = await response.json();
  if (!response.ok) {
    const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    throw new Error(detail);
  }
  return body as T;
}

export const api = {
  health: () => request<Health>("/api/health"),
  account: () => request<Account>("/api/paper/account"),
  candles: (symbol: string, interval: string, source: string) =>
    request<{ candles: Candle[] }>(`/api/market/candles?symbol=${symbol}&interval=${interval}&limit=240&source=${source}`),
  analysis: (symbol: string, source: string) =>
    request<Analysis>(`/api/analysis?symbol=${symbol}&source=${source}`),
  backtest: (symbol: string, interval: string) =>
    request<Backtest>("/api/backtests", {
      method: "POST",
      body: JSON.stringify({ symbol, interval, source: "synthetic", bars: 240, seed: 4 }),
    }),
  orders: () => request<Order[]>("/api/orders"),
  trades: () => request<Trade[]>("/api/trades"),
  propose: (payload: Record<string, unknown>) =>
    request<Order>("/api/orders/proposals", { method: "POST", body: JSON.stringify(payload) }),
  approve: (id: number) => request<Order>(`/api/orders/${id}/approve`, { method: "POST", body: "{}" }),
  reject: (id: number) => request<Order>(`/api/orders/${id}/reject`, { method: "POST", body: "{}" }),
  execute: (id: number) => request<{ order: Order }>(`/api/orders/${id}/execute`, { method: "POST" }),
  shutdown: () =>
    request<{ engaged: boolean }>("/api/admin/shutdown", {
      method: "POST",
      body: JSON.stringify({ confirm: true, reason: "Operator emergency shutdown from the desk." }),
    }),
  resume: (phrase: string) =>
    request<{ engaged: boolean }>("/api/admin/resume", { method: "POST", body: JSON.stringify({ phrase }) }),
  reset: () => request<Account>("/api/paper/reset", { method: "POST", body: JSON.stringify({ confirm: true }) }),
  signals: (symbol: string, source: string) =>
    request<SignalBook>(`/api/signals/live?symbol=${symbol}&source=${source}`),
  ai: (symbol: string, source: string) =>
    request<{ review: AiReview }>(`/api/ai/review?symbol=${symbol}&source=${source}`, { method: "POST" }),
  portfolio: () => request<Portfolio>("/api/portfolio"),
  journal: (symbol = "", strategy = "", outcome = "") =>
    request<JournalRow[]>(`/api/journal?symbol=${symbol}&strategy=${strategy}&outcome=${outcome}`),
  report: (period: "daily" | "weekly") => request<Report>(`/api/reports/${period}`),
  strategyPerformance: () => request<StrategyPerformance>("/api/performance/strategies"),
  notifications: () => request<Notice[]>("/api/notifications"),
  markRead: (id: number) => request<{ read: boolean }>(`/api/notifications/${id}/read`, { method: "POST" }),
  strategies: () => request<Record<string, boolean>>("/api/strategies"),
  setStrategy: (name: string, enabled: boolean) =>
    request<Record<string, boolean>>("/api/strategies", { method: "POST", body: JSON.stringify({ name, enabled }) }),
  monitoring: () => request<Monitor>("/api/monitoring"),
  balances: () => request<Balances>("/api/exchange/balances"),
  orderBook: (symbol: string) => request<OrderBook>(`/api/market/orderbook?symbol=${symbol}`),
  rules: (symbol: string) => request<Rules>(`/api/market/rules?symbol=${symbol}`),
  working: () => request<Working[]>("/api/paper/working"),
  placeWorking: (payload: Record<string, unknown>) =>
    request<Working>("/api/paper/working", { method: "POST", body: JSON.stringify(payload) }),
};

export type SignalBook = {
  symbol: string;
  source: string;
  interval: string;
  regime: { trend: string; volatility: string; tradable: boolean; notes: string[] };
  signals: {
    strategy: string;
    action: string;
    entry: number | null;
    stop_loss: number | null;
    take_profit: number | null;
    risk_reward: number | null;
    confidence: number | null;
    regime: string;
    reason: string;
  }[];
};

export type AiReview = {
  source: string;
  summary: string;
  conflicts: string[];
  ranked: { strategy: string; confidence: number | null; reason: string }[];
  risk_note: string;
  provider_error: string | null;
};
export type Portfolio = {
  label: string;
  starting_balance: number;
  equity: number;
  available_balance: number;
  invested_capital: number;
  realized_pnl: number;
  unrealized_pnl: number;
  daily_pnl: number;
  weekly_pnl: number;
  monthly_pnl: number;
  total_return: number;
  exposure: number;
  allocation: { symbol: string; weight: number }[];
  open_positions: Account["positions"];
  note: string;
};
export type JournalRow = {
  id: number;
  created_at: string | null;
  symbol: string;
  strategy: string;
  side: string;
  entry_price: number;
  exit_price: number | null;
  stop_loss: number | null;
  take_profit: number | null;
  quantity: number;
  fee: number;
  realized_pnl: number;
  regime: string;
  reason: string;
  exit_reason: string;
  outcome: string;
  mode: string;
};
export type Report = {
  period_days: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  net_profit: number;
  fees: number;
  win_rate: number;
  max_drawdown: number | null;
  open_positions: Account["positions"];
  risk_warnings: string[];
  system_health: string;
  sample_note: string;
};
export type StrategyPerformance = {
  strategies: { strategy: string; trades: number; net: number; wins: number; win_rate: number }[];
  best: string | null;
  worst: string | null;
  note: string;
};
export type Notice = { id: number; created_at: string; kind: string; message: string; read: boolean };
export type Monitor = {
  application: string;
  database: string;
  testnet: boolean;
  live_trading_sealed: boolean;
  kill_switch: boolean;
  market_last_refresh: string | null;
  market_last_error: string | null;
  credentials_configured: boolean;
  entries_suspended: boolean;
};
export type Balances = { available: boolean; reason: string; balances: { asset: string; free: string; locked: string }[] };
export type OrderBook = { symbol: string; bids: string[][]; asks: string[][]; source: string };
export type Rules = { symbol: string; min_qty: number; step_size: number; min_notional: number; tick_size: number };
export type Working = {
  id: number;
  symbol: string;
  side: string;
  order_type: string;
  limit_price: number | null;
  stop_price: number | null;
  take_profit: number | null;
  quantity: number | null;
  status: string;
};
