import { useEffect, useState, type ReactNode } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  api,
  type Account,
  type Analysis,
  type Backtest,
  type Balances,
  type Health,
  type JournalRow,
  type Monitor,
  type Notice,
  type Order,
  type Portfolio,
  type Report,
  type SignalBook,
  type StrategyPerformance,
  type Trade,
} from "./api";
import { CandleChart } from "./components/CandleChart";
import { money, pct, price } from "./format";

const PAGES = [
  "Overview",
  "Markets",
  "Analysis",
  "Signals",
  "AI",
  "Strategies",
  "Backtest",
  "Paper",
  "Portfolio",
  "Positions",
  "Journal",
  "Performance",
  "Risk",
  "Approvals",
  "Notifications",
  "Monitoring",
  "Settings",
] as const;

type Page = (typeof PAGES)[number];
const SYMBOLS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT"];

export function App() {
  const [page, setPage] = useState<Page>("Overview");
  const [health, setHealth] = useState<Health | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = async () => {
    const [nextHealth, nextAccount] = await Promise.all([api.health(), api.account()]);
    setHealth(nextHealth);
    setAccount(nextAccount);
  };

  useEffect(() => {
    refresh().catch((reason: Error) => setError(reason.message));
    const timer = window.setInterval(() => refresh().catch((reason: Error) => setError(reason.message)), 10000);
    return () => window.clearInterval(timer);
  }, []);

  const run = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Request failed");
    }
  };

  return (
    <div className="min-h-screen bg-stone-950 text-stone-100">
      <div className="mx-auto flex max-w-7xl flex-col gap-4 p-4 md:flex-row">
        <aside className="md:w-52 md:shrink-0">
          <p className="text-xs uppercase tracking-widest text-amber-300">Spot desk</p>
          <h1 className="mb-3 text-xl font-semibold">Binance Testnet</h1>
          <nav className="flex gap-2 overflow-x-auto md:flex-col">
            {PAGES.map((item) => (
              <button
                key={item}
                className={`rounded px-3 py-1.5 text-left text-sm ${page === item ? "bg-amber-400 text-stone-950" : "bg-stone-900 text-stone-300"}`}
                onClick={() => setPage(item)}
              >
                {item}
              </button>
            ))}
          </nav>
        </aside>
        <main className="min-w-0 flex-1 space-y-4">
          <div className="flex flex-wrap gap-2 text-xs">
            <span className="rounded bg-emerald-900 px-2 py-1">Testnet data</span>
            <span className="rounded bg-stone-800 px-2 py-1">Paper execution</span>
            <span className="rounded bg-amber-900 px-2 py-1">Live sealed</span>
            <span className={`rounded px-2 py-1 ${health?.kill_switch ? "bg-rose-800" : "bg-emerald-900"}`}>
              {health?.kill_switch ? "Shutdown engaged" : "Routing open"}
            </span>
          </div>
          {error && <p className="rounded border border-rose-700 bg-rose-950 px-3 py-2 text-sm">{error}</p>}
          {page === "Overview" && <Overview health={health} account={account} />}
          {page === "Markets" && <Markets onError={setError} />}
          {page === "Analysis" && <AnalysisPage onError={setError} />}
          {page === "Signals" && <SignalsPage onError={setError} />}
          {page === "AI" && <AiPage onError={setError} />}
          {page === "Strategies" && <StrategiesPage onError={setError} />}
          {page === "Backtest" && <BacktestPage onError={setError} />}
          {page === "Paper" && <PaperPage account={account} run={run} />}
          {page === "Portfolio" && <PortfolioPage onError={setError} />}
          {page === "Positions" && <Positions account={account} />}
          {page === "Journal" && <JournalPage onError={setError} />}
          {page === "Performance" && <PerformancePage onError={setError} />}
          {page === "Risk" && <RiskPage health={health} account={account} run={run} />}
          {page === "Approvals" && <Approvals run={run} />}
          {page === "Notifications" && <NotificationsPage onError={setError} />}
          {page === "Monitoring" && <MonitoringPage onError={setError} />}
          {page === "Settings" && <SettingsPage health={health} />}
        </main>
      </div>
    </div>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-stone-800 bg-stone-900 p-4">
      <h2 className="mb-3 text-sm uppercase tracking-wide text-stone-400">{title}</h2>
      {children}
    </section>
  );
}

function Overview({ health, account }: { health: Health | null; account: Account | null }) {
  const prices = health?.market.prices ?? {};
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Market cards">
        <div className="grid grid-cols-2 gap-3">
          {SYMBOLS.map((symbol) => (
            <div key={symbol} className="rounded bg-stone-950 p-3">
              <p className="text-xs text-stone-400">{symbol}</p>
              <p className="text-lg">{prices[symbol] == null ? "Unavailable" : price(prices[symbol])}</p>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs text-stone-500">
          {health?.market.last_error
            ? health.market.last_error
            : health?.market.last_refresh
              ? `Cache refreshed ${health.market.last_refresh}`
              : "Prices appear after the backend polls Binance Spot Testnet."}
        </p>
      </Panel>
      <Panel title="Paper book">
        <p>Equity {account ? money(account.equity) : "Unavailable"}</p>
        <p>Daily P&L {account ? money(account.daily_pnl) : "Unavailable"}</p>
        <p>Open positions {account ? account.positions.length : "Unavailable"}</p>
        <p className="mt-2 text-xs text-stone-500">These balances are simulated. They are not a Binance account.</p>
      </Panel>
    </div>
  );
}

function Markets({ onError }: { onError: (message: string) => void }) {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [candles, setCandles] = useState<import("./api").Candle[]>([]);
  const [book, setBook] = useState<string>("");
  const [rules, setRules] = useState<string>("");

  useEffect(() => {
    api.candles(symbol, "1h", "testnet").then((payload) => setCandles(payload.candles)).catch((reason: Error) => onError(reason.message));
    api.orderBook(symbol).then((payload) => setBook(`${payload.bids.length} bids / ${payload.asks.length} asks`)).catch((reason: Error) => setBook(reason.message));
    api.rules(symbol).then((payload) => setRules(`min qty ${payload.min_qty}, step ${payload.step_size}, min notional ${payload.min_notional}`)).catch((reason: Error) => setRules(reason.message));
  }, [symbol, onError]);

  return (
    <Panel title="Live markets">
      <SymbolSelect value={symbol} onChange={setSymbol} />
      <p className="my-2 text-xs text-stone-400">Source: Binance Spot Testnet public klines, depth, and exchange rules.</p>
      {candles.length ? <CandleChart candles={candles} /> : <p>Candle data is unavailable.</p>}
      <p className="mt-3 text-sm">Book: {book || "Unavailable"}</p>
      <p className="text-sm">Rules: {rules || "Unavailable"}</p>
    </Panel>
  );
}

function AnalysisPage({ onError }: { onError: (message: string) => void }) {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [source, setSource] = useState("testnet");
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  useEffect(() => {
    api.analysis(symbol, source).then(setAnalysis).catch((reason: Error) => onError(reason.message));
  }, [symbol, source, onError]);
  return (
    <Panel title="Technical analysis">
      <div className="mb-3 flex gap-2">
        <SymbolSelect value={symbol} onChange={setSymbol} />
        <SourceSelect value={source} onChange={setSource} />
      </div>
      {analysis ? (
        <>
          <p>Regime {analysis.regime}. Bias {analysis.bias}. Action {analysis.action}.</p>
          <p className="mt-2 text-sm text-stone-300">{analysis.narrative}</p>
          <div className="mt-3 grid gap-2 md:grid-cols-3">
            {analysis.snapshots.map((item) => (
              <div key={item.interval} className="rounded bg-stone-950 p-3 text-sm">
                <p>{item.interval} close {price(item.close)}</p>
                <p>RSI {price(item.rsi)} · ATR {price(item.atr)}</p>
                <p>EMA {price(item.ema_fast)} / {price(item.ema_slow)}</p>
              </div>
            ))}
          </div>
        </>
      ) : (
        <p>Analysis is unavailable for this source.</p>
      )}
    </Panel>
  );
}

function SignalsPage({ onError }: { onError: (message: string) => void }) {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [source, setSource] = useState("synthetic");
  const [book, setBook] = useState<SignalBook | null>(null);
  useEffect(() => {
    api.signals(symbol, source).then(setBook).catch((reason: Error) => onError(reason.message));
  }, [symbol, source, onError]);
  return (
    <Panel title="Trading signals">
      <div className="mb-3 flex gap-2">
        <SymbolSelect value={symbol} onChange={setSymbol} />
        <SourceSelect value={source} onChange={setSource} />
      </div>
      {book ? (
        <>
          <p className="text-sm">Regime {book.regime.trend}, volatility {book.regime.volatility}, tradable {String(book.regime.tradable)}.</p>
          <ul className="mt-3 space-y-2 text-sm">
            {book.signals.map((item) => (
              <li key={item.strategy} className="rounded bg-stone-950 p-3">
                <strong>{item.strategy}</strong> {item.action}
                {item.entry != null && ` · entry ${price(item.entry)} stop ${price(item.stop_loss)} target ${price(item.take_profit)}`}
                <p className="text-stone-400">{item.reason}</p>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>Signals are unavailable.</p>
      )}
    </Panel>
  );
}

function AiPage({ onError }: { onError: (message: string) => void }) {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [text, setText] = useState("No review has been requested.");
  return (
    <Panel title="AI market analysis">
      <div className="mb-3 flex gap-2">
        <SymbolSelect value={symbol} onChange={setSymbol} />
        <button
          className="rounded bg-amber-400 px-3 py-1 text-sm text-stone-950"
          onClick={() => {
            api.ai(symbol, "synthetic").then((payload) => {
              const review = payload.review;
              setText(`${review.summary} Source: ${review.source}. ${review.risk_note}${review.provider_error ? ` Provider: ${review.provider_error}` : ""}`);
            }).catch((reason: Error) => onError(reason.message));
          }}
        >
          Review closed candles
        </button>
      </div>
      <p className="text-sm">{text}</p>
    </Panel>
  );
}

function StrategiesPage({ onError }: { onError: (message: string) => void }) {
  const [flags, setFlags] = useState<Record<string, boolean>>({});
  const load = () => api.strategies().then(setFlags).catch((reason: Error) => onError(reason.message));
  useEffect(() => {
    load();
  }, [onError]);
  return (
    <Panel title="Strategy management">
      {Object.keys(flags).length === 0 && <p>Strategy flags are unavailable.</p>}
      {Object.entries(flags).map(([name, enabled]) => (
        <label key={name} className="flex items-center justify-between border-b border-stone-800 py-2 text-sm">
          {name}
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => {
              api.setStrategy(name, event.target.checked).then(setFlags).catch((reason: Error) => onError(reason.message));
            }}
          />
        </label>
      ))}
    </Panel>
  );
}

function BacktestPage({ onError }: { onError: (message: string) => void }) {
  const [result, setResult] = useState<Backtest | null>(null);
  return (
    <Panel title="Backtesting">
      <p className="mb-3 text-xs text-stone-400">This run uses a labeled synthetic sample. It is not evidence of future profit.</p>
      <button
        className="rounded bg-amber-400 px-3 py-1 text-sm text-stone-950"
        onClick={() => api.backtest("BTCUSDT", "1h").then(setResult).catch((reason: Error) => onError(reason.message))}
      >
        Run synthetic sample
      </button>
      {result && (
        <div className="mt-4">
          <p>Return {pct(result.total_return)} · trades {result.trade_count} · max drawdown {pct(result.max_drawdown)} · fees {money(result.fees_paid)}</p>
          <div className="mt-3 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={result.equity_curve.map((point) => ({ time: point.time, equity: point.equity }))}>
                <XAxis dataKey="time" hide />
                <YAxis domain={["auto", "auto"]} />
                <Tooltip />
                <Bar dataKey="equity" fill="#fbbf24" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </Panel>
  );
}

function PaperPage({ account, run }: { account: Account | null; run: (action: () => Promise<unknown>) => Promise<void> }) {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [stop, setStop] = useState("90");
  const [limit, setLimit] = useState("");
  return (
    <Panel title="Paper trading">
      <p className="text-sm">Cash {account ? money(account.cash) : "Unavailable"} · equity {account ? money(account.equity) : "Unavailable"}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <SymbolSelect value={symbol} onChange={setSymbol} />
        <input className="rounded bg-stone-950 px-2 py-1" value={stop} onChange={(event) => setStop(event.target.value)} placeholder="stop" />
        <input className="rounded bg-stone-950 px-2 py-1" value={limit} onChange={(event) => setLimit(event.target.value)} placeholder="limit, optional" />
        <button
          className="rounded bg-emerald-500 px-3 py-1 text-sm text-stone-950"
          onClick={() =>
            run(async () => {
              if (limit) {
                await api.placeWorking({ symbol, side: "BUY", order_type: "limit", limit_price: Number(limit), stop_price: Number(stop), quantity: 0.01 });
                return;
              }
              const created = await api.propose({ symbol, side: "BUY", stop_price: Number(stop), mode: "paper" });
              await api.approve(created.id);
              await api.execute(created.id);
            })
          }
        >
          Buy
        </button>
        <button className="rounded bg-rose-400 px-3 py-1 text-sm text-stone-950" onClick={() => run(async () => {
          const created = await api.propose({ symbol, side: "SELL", mode: "paper" });
          await api.approve(created.id);
          await api.execute(created.id);
        })}>
          Close
        </button>
        <button className="rounded bg-stone-700 px-3 py-1 text-sm" onClick={() => run(() => api.reset())}>Reset paper book</button>
      </div>
    </Panel>
  );
}

function PortfolioPage({ onError }: { onError: (message: string) => void }) {
  const [book, setBook] = useState<Portfolio | null>(null);
  const [balances, setBalances] = useState<Balances | null>(null);
  useEffect(() => {
    api.portfolio().then(setBook).catch((reason: Error) => onError(reason.message));
    api.balances().then(setBalances).catch((reason: Error) => onError(reason.message));
  }, [onError]);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Paper portfolio">
        {book ? (
          <>
            <p>Start {money(book.starting_balance)} · equity {money(book.equity)} · cash {money(book.available_balance)}</p>
            <p>Invested {money(book.invested_capital)} · exposure {pct(book.exposure)} · return {pct(book.total_return)}</p>
            <p>Realised {money(book.realized_pnl)} · unrealised {money(book.unrealized_pnl)}</p>
            <p>Daily {money(book.daily_pnl)} · weekly {money(book.weekly_pnl)} · monthly {money(book.monthly_pnl)}</p>
            <p className="mt-2 text-xs text-stone-500">{book.note}</p>
          </>
        ) : (
          <p>Portfolio is unavailable.</p>
        )}
      </Panel>
      <Panel title="Binance Spot Testnet balances">
        {balances?.available ? (
          balances.balances.map((item) => (
            <p key={item.asset}>{item.asset} free {item.free} locked {item.locked}</p>
          ))
        ) : (
          <p>{balances?.reason ?? "Testnet balances are unavailable."}</p>
        )}
      </Panel>
    </div>
  );
}

function Positions({ account }: { account: Account | null }) {
  return (
    <Panel title="Open paper positions">
      {account && account.positions.length > 0 ? (
        account.positions.map((item) => (
          <p key={item.symbol}>{item.symbol} qty {item.quantity} avg {price(item.avg_price)} mark {price(item.mark)}</p>
        ))
      ) : (
        <p>{account ? "No open paper positions." : "Positions are unavailable."}</p>
      )}
    </Panel>
  );
}

function JournalPage({ onError }: { onError: (message: string) => void }) {
  const [rows, setRows] = useState<JournalRow[]>([]);
  const [symbol, setSymbol] = useState("");
  const [outcome, setOutcome] = useState("");
  const load = (nextSymbol: string, nextOutcome: string) => {
    api.journal(nextSymbol, "", nextOutcome).then(setRows).catch((reason: Error) => onError(reason.message));
  };
  useEffect(() => {
    load("", "");
  }, [onError]);
  return (
    <Panel title="Trade journal">
      <div className="mb-3 flex gap-2">
        <select className="rounded bg-stone-950 px-2 py-1" value={symbol} onChange={(event) => { setSymbol(event.target.value); load(event.target.value, outcome); }}>
          <option value="">All pairs</option>
          {SYMBOLS.map((item) => <option key={item}>{item}</option>)}
        </select>
        <select className="rounded bg-stone-950 px-2 py-1" value={outcome} onChange={(event) => { setOutcome(event.target.value); load(symbol, event.target.value); }}>
          <option value="">All outcomes</option>
          <option value="win">Winning</option>
          <option value="loss">Losing</option>
        </select>
        <a className="rounded bg-stone-800 px-3 py-1 text-sm" href={`/api/journal/export.csv?symbol=${symbol}&outcome=${outcome}`}>Export CSV</a>
      </div>
      {rows.length === 0 ? <p>No journal rows match this filter.</p> : rows.map((row) => (
        <p key={row.id} className="border-b border-stone-800 py-2 text-sm">
          {row.symbol} {row.side} {row.outcome} pnl {money(row.realized_pnl)} fee {money(row.fee)} · {row.strategy}
        </p>
      ))}
    </Panel>
  );
}

function PerformancePage({ onError }: { onError: (message: string) => void }) {
  const [stats, setStats] = useState<StrategyPerformance | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  useEffect(() => {
    api.strategyPerformance().then(setStats).catch((reason: Error) => onError(reason.message));
    api.report("weekly").then(setReport).catch((reason: Error) => onError(reason.message));
  }, [onError]);
  return (
    <Panel title="Performance and weekly report">
      <p className="text-sm">{stats?.note ?? "Performance is unavailable."}</p>
      <p className="text-sm">Best {stats?.best ?? "Unavailable"} · worst {stats?.worst ?? "Unavailable"}</p>
      {report && (
        <p className="mt-2 text-sm">
          Weekly trades {report.total_trades}, wins {report.winning_trades}, losses {report.losing_trades}, net {money(report.net_profit)}, fees {money(report.fees)}, win rate {pct(report.win_rate)}.
          {report.risk_warnings.length ? ` Warnings: ${report.risk_warnings.join(" ")}` : ""}
        </p>
      )}
      <p className="mt-2 text-xs text-stone-500">{report?.sample_note}</p>
    </Panel>
  );
}

function RiskPage({ health, account, run }: { health: Health | null; account: Account | null; run: (action: () => Promise<unknown>) => Promise<void> }) {
  const [phrase, setPhrase] = useState("");
  return (
    <Panel title="Risk and emergency shutdown">
      <p>Risk per trade {health ? pct(health.risk.max_risk_per_trade) : "Unavailable"} · daily loss limit {health ? pct(health.risk.max_daily_loss) : "Unavailable"}</p>
      <p>Daily P&L fraction {account ? pct(account.daily_pnl_fraction) : "Unavailable"}</p>
      <div className="mt-3 flex gap-2">
        <button className="rounded bg-rose-500 px-3 py-1 text-sm" onClick={() => run(() => api.shutdown())}>Engage shutdown</button>
        <input className="rounded bg-stone-950 px-2 py-1" value={phrase} onChange={(event) => setPhrase(event.target.value)} placeholder="RESUME" />
        <button className="rounded bg-stone-700 px-3 py-1 text-sm" onClick={() => run(() => api.resume(phrase))}>Resume</button>
      </div>
    </Panel>
  );
}

function Approvals({ run }: { run: (action: () => Promise<unknown>) => Promise<void> }) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [trades, setTrades] = useState<Trade[]>([]);
  const load = () => Promise.all([api.orders(), api.trades()]).then(([nextOrders, nextTrades]) => {
    setOrders(nextOrders);
    setTrades(nextTrades);
  });
  useEffect(() => {
    load().catch(() => undefined);
  }, []);
  return (
    <Panel title="Trade approvals">
      {orders.length === 0 && <p>No approval records yet.</p>}
      {orders.map((order) => (
        <div key={order.id} className="flex flex-wrap items-center gap-2 border-b border-stone-800 py-2 text-sm">
          <span>#{order.id} {order.symbol} {order.side} {order.mode} {order.approval_status}/{order.status}</span>
          <button className="rounded bg-stone-800 px-2" onClick={() => run(async () => { await api.approve(order.id); await load(); })}>Approve</button>
          <button className="rounded bg-stone-800 px-2" onClick={() => run(async () => { await api.reject(order.id); await load(); })}>Reject</button>
          <button className="rounded bg-amber-400 px-2 text-stone-950" onClick={() => run(async () => { try { await api.execute(order.id); } finally { await load(); } })}>Execute</button>
        </div>
      ))}
      <p className="mt-3 text-xs text-stone-500">Recent fills {trades.length}. Live mode stays blocked.</p>
    </Panel>
  );
}

function NotificationsPage({ onError }: { onError: (message: string) => void }) {
  const [rows, setRows] = useState<Notice[]>([]);
  const load = () => api.notifications().then(setRows).catch((reason: Error) => onError(reason.message));
  useEffect(() => {
    load();
  }, [onError]);
  return (
    <Panel title="Notifications">
      {rows.length === 0 && <p>No notifications.</p>}
      {rows.map((row) => (
        <button key={row.id} className="block w-full border-b border-stone-800 py-2 text-left text-sm" onClick={() => api.markRead(row.id).then(load)}>
          {row.read ? "Read" : "New"} · {row.kind}: {row.message}
        </button>
      ))}
    </Panel>
  );
}

function MonitoringPage({ onError }: { onError: (message: string) => void }) {
  const [monitor, setMonitor] = useState<Monitor | null>(null);
  useEffect(() => {
    api.monitoring().then(setMonitor).catch((reason: Error) => onError(reason.message));
  }, [onError]);
  return (
    <Panel title="System monitoring">
      {monitor ? (
        <>
          <p>Application {monitor.application} · database {monitor.database} · testnet {String(monitor.testnet)}</p>
          <p>Live sealed {String(monitor.live_trading_sealed)} · kill switch {String(monitor.kill_switch)}</p>
          <p>Last refresh {monitor.market_last_refresh ?? "Unavailable"}</p>
          <p>Last error {monitor.market_last_error ?? "None"}</p>
          <p>New entries {monitor.entries_suspended ? "suspended" : "allowed"}</p>
        </>
      ) : (
        <p>Monitoring is unavailable.</p>
      )}
    </Panel>
  );
}

function SettingsPage({ health }: { health: Health | null }) {
  return (
    <Panel title="Application settings">
      <p>Execution mode {health?.execution_mode ?? "Unavailable"}</p>
      <p>Credentials {health?.credentials_configured ? "configured for Testnet" : "not configured"}</p>
      <p>Database {health?.database ?? "Unavailable"}</p>
      <p className="mt-2 text-xs text-stone-500">Secrets stay in the environment. This page does not display API keys. Live trading cannot be enabled from the desk.</p>
    </Panel>
  );
}

function SymbolSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <select className="rounded bg-stone-950 px-2 py-1" value={value} onChange={(event) => onChange(event.target.value)}>
      {SYMBOLS.map((item) => <option key={item}>{item}</option>)}
    </select>
  );
}

function SourceSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <select className="rounded bg-stone-950 px-2 py-1" value={value} onChange={(event) => onChange(event.target.value)}>
      <option value="testnet">testnet</option>
      <option value="cache">cache</option>
      <option value="synthetic">synthetic</option>
    </select>
  );
}
