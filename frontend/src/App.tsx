import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ExternalLink,
  Layers,
  Loader2,
  LogOut,
  Moon,
  Newspaper,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Sun,
} from "lucide-react";
import {
  AnalysisReport,
  Language,
  PortfolioPosition,
  QuoteItem,
  SearchResultItem,
  StrategyPlaybook,
  StreamProgressItem,
  ViewMode,
  WatchlistEntry,
} from "./types/report";
import { t } from "./i18n/translations";
import {
  AuthStatus,
  fetchAuthStatus,
  fetchBatchQuotes,
  fetchPresets,
  fetchPrivatePortfolio,
  fetchStrategies,
  fetchTickerSnapshot,
  fetchUsdHkdRate,
  HitlReviewPayload,
  logoutAccount,
  resumeLiveAnalysis,
  savePrivatePortfolio,
  searchTickers,
  streamLiveAnalysis,
} from "./lib/api";
import { ValuationThermometer } from "./components/ValuationThermometer";
import { ProMetricsPanel } from "./components/ProMetricsPanel";
import { CompounderCards } from "./components/CompounderCards";
import { PriceRangeChart } from "./components/PriceRangeChart";
import { BullBearDebate } from "./components/BullBearDebate";
import { RiskRadar } from "./components/RiskRadar";
import { StrategyDrawer } from "./components/StrategyDrawer";
import { AgentTraceDrawer } from "./components/AgentTraceDrawer";
import { WatchlistPortfolioPanel } from "./components/WatchlistPortfolioPanel";
import { ResearchChatbot } from "./components/ResearchChatbot";
import { PortfolioDashboard } from "./components/PortfolioDashboard";
import { AppTheme, SettingsModal } from "./components/SettingsModal";
import { LoginGate } from "./components/LoginGate";
import { AnalysisReportModal } from "./components/AnalysisReportModal";
import { NewsSummaryPanel } from "./components/NewsSummaryPanel";
import {
  DEMO_CASH_HKD,
  DEMO_POSITIONS,
  DEMO_WATCHLIST,
} from "./data/defaultPortfolio";

const PRESET_PILLS = [
  { ticker: "VOO", label: "VOO (S&P 500)" },
  { ticker: "QQQM", label: "QQQM (Nasdaq 100)" },
  { ticker: "AAPL", label: "AAPL" },
  { ticker: "NVDA", label: "NVDA" },
  { ticker: "TTWO", label: "TTWO" },
];

const DEFAULT_WATCHLIST: WatchlistEntry[] = [
  { ticker: "VOO", name: "Vanguard S&P 500 ETF", asset_type: "ETF" },
  { ticker: "QQQM", name: "Invesco NASDAQ 100 ETF", asset_type: "ETF" },
  { ticker: "AAPL", name: "Apple Inc.", asset_type: "EQUITY" },
  { ticker: "NVDA", name: "NVIDIA Corporation", asset_type: "EQUITY" },
  { ticker: "TTWO", name: "Take-Two Interactive", asset_type: "EQUITY" },
  { ticker: "0700.HK", name: "Tencent Holdings", asset_type: "EQUITY" },
];

const FALLBACK_STRATEGY: StrategyPlaybook = {
  strategy_id: "steady_compounder",
  name: { en: "Steady Long-Term Compounder", zh: "稳健长期复利策略" },
  description: {
    en: "Balances quality profitability, real cash flow, and reasonable entry price.",
    zh: "兼顾高赚钱效率、真实自由现金流与防追高估值安全边际。",
  },
  quant_rules: {
    max_valuation_temp: 65,
    min_roe_pct: 15.0,
    require_positive_fcf: true,
    min_revenue_growth_pct: 5.0,
    max_debt_to_equity: 1.5,
    max_fair_pe: 28.0,
  },
  qualitative_checks: [],
  custom_focus: "",
};

const NODE_TO_STEP: Record<string, number> = {
  planner: 0,
  quant_agent: 1,
  news_agent: 1,
  strategy_and_debate: 2,
  critic_guardrail: 3,
  composer: 3,
};

function loadLS<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export default function App() {
  const [lang, setLang] = useState<Language>("zh");
  const [authChecking, setAuthChecking] = useState(true);
  const [authState, setAuthState] = useState<AuthStatus>({
    auth_required: false,
    authenticated: false,
    username: null,
    role: null,
  });
  const [privatePortfolioEnabled, setPrivatePortfolioEnabled] = useState(false);
  const privatePortfolioLoadedRef = useRef(false);
  const [theme, setTheme] = useState<AppTheme>(() => loadLS("ig_theme", "blue"));
  const [viewMode, setViewMode] = useState<ViewMode>(() => loadLS("vg_view_mode", "pro"));
  const [refreshIntervalSec, setRefreshIntervalSec] = useState<number>(() =>
    loadLS("ig_refresh_sec_v2", 0)
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [tickerInput, setTickerInput] = useState("");
  const [topSearchResults, setTopSearchResults] = useState<SearchResultItem[]>([]);
  const [topSearchOpen, setTopSearchOpen] = useState(false);
  const [isTopSearching, setIsTopSearching] = useState(false);

  const [strategies, setStrategies] = useState<StrategyPlaybook[]>([FALLBACK_STRATEGY]);
  const [activeStrategy, setActiveStrategy] = useState<StrategyPlaybook>(FALLBACK_STRATEGY);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [passcode, setPasscode] = useState("");

  const [presets, setPresets] = useState<AnalysisReport[]>([]);
  const [activeReport, setActiveReport] = useState<AnalysisReport | null>(null);
  const [reportSource, setReportSource] = useState<"preset" | "snapshot" | "live">("preset");
  const [isLoadingSnapshot, setIsLoadingSnapshot] = useState(false);

  // Watchlist & Portfolio (persisted per-user in localStorage; auto-synced with gitignored server file when present)
  const [watchlist, setWatchlist] = useState<WatchlistEntry[]>(() =>
    loadLS("vg_watchlist", DEMO_WATCHLIST)
  );
  const [positions, setPositions] = useState<PortfolioPosition[]>(() => {
    const saved = loadLS<PortfolioPosition[]>("vg_positions", []);
    return saved.length > 0 ? saved : DEMO_POSITIONS;
  });
  const [displayCurrency, setDisplayCurrency] = useState<"HKD" | "USD">(() =>
    loadLS("vg_display_ccy", "HKD")
  );
  const [usdHkdRate, setUsdHkdRate] = useState<number>(7.78);
  const [cashBalance, setCashBalance] = useState<number>(() =>
    loadLS("vg_cash", DEMO_CASH_HKD)
  );
  const [quotes, setQuotes] = useState<Record<string, QuoteItem>>({});
  const [isRefreshingQuotes, setIsRefreshingQuotes] = useState(false);

  const [isStreaming, setIsStreaming] = useState(false);
  const [interactiveMode, setInteractiveMode] = useState(false);
  const [hitlPending, setHitlPending] = useState<{
    threadId: string;
    review: HitlReviewPayload;
  } | null>(null);
  const [hitlCustomNote, setHitlCustomNote] = useState("");
  const [aiReportModalOpen, setAiReportModalOpen] = useState(false);
  const [freshAiTicker, setFreshAiTicker] = useState<string | null>(null);
  const [activeStep, setActiveStep] = useState(0);
  const [liveStatus, setLiveStatus] = useState("");
  const [streamLog, setStreamLog] = useState<StreamProgressItem[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("ig_theme", JSON.stringify(theme));
  }, [theme]);
  useEffect(() => localStorage.setItem("ig_refresh_sec_v2", JSON.stringify(refreshIntervalSec)), [refreshIntervalSec]);
  useEffect(() => localStorage.setItem("vg_view_mode", JSON.stringify(viewMode)), [viewMode]);
  useEffect(() => localStorage.setItem("vg_watchlist", JSON.stringify(watchlist)), [watchlist]);
  useEffect(() => localStorage.setItem("vg_positions", JSON.stringify(positions)), [positions]);
  useEffect(() => localStorage.setItem("vg_display_ccy", JSON.stringify(displayCurrency)), [displayCurrency]);
  useEffect(() => localStorage.setItem("vg_cash", JSON.stringify(cashBalance)), [cashBalance]);

  const isAuthorized = !authChecking && (!authState.auth_required || authState.authenticated);

  // Check authentication status on mount
  useEffect(() => {
    fetchAuthStatus()
      .then((status) => setAuthState(status))
      .finally(() => setAuthChecking(false));
  }, []);

  // Load gitignored private portfolio from backend if present (owner's local & VPS instances only)
  useEffect(() => {
    if (!isAuthorized) return;
    fetchPrivatePortfolio().then((res) => {
      if (res.enabled) {
        setPrivatePortfolioEnabled(true);
        if (Array.isArray(res.positions) && res.positions.length > 0) {
          setPositions(res.positions);
        }
        if (Array.isArray(res.watchlist) && res.watchlist.length > 0) {
          setWatchlist(res.watchlist);
        }
        if (typeof res.cash_hkd === "number") {
          setCashBalance(res.cash_hkd);
        }
        setTimeout(() => {
          privatePortfolioLoadedRef.current = true;
        }, 0);
      }
    });
  }, [isAuthorized]);

  // Persist edits back to private portfolio file when enabled
  useEffect(() => {
    if (!isAuthorized || !privatePortfolioEnabled || !privatePortfolioLoadedRef.current) return;
    const timer = setTimeout(() => {
      void savePrivatePortfolio({ cash_hkd: cashBalance, positions, watchlist });
    }, 600);
    return () => clearTimeout(timer);
  }, [isAuthorized, privatePortfolioEnabled, cashBalance, positions, watchlist]);

  // Fetch USD/HKD live rate & strategies on mount (after auth)
  useEffect(() => {
    if (!isAuthorized) return;
    fetchUsdHkdRate().then(setUsdHkdRate);
    fetchStrategies()
      .then((list) => {
        if (list.length > 0) {
          setStrategies(list);
          setActiveStrategy(list[0]);
        }
      })
      .catch(() => {});
  }, [isAuthorized]);

  // Top global search bar autocomplete (Futu-style search by ticker or company name)
  useEffect(() => {
    const q = tickerInput.trim();
    if (!q || !topSearchOpen) {
      setTopSearchResults([]);
      return;
    }
    const timer = setTimeout(() => {
      setIsTopSearching(true);
      searchTickers(q)
        .then(setTopSearchResults)
        .finally(() => setIsTopSearching(false));
    }, 280);
    return () => clearTimeout(timer);
  }, [tickerInput, topSearchOpen]);

  // Load presets on language change
  useEffect(() => {
    if (!isAuthorized) return;
    fetchPresets(lang)
      .then((list) => {
        setPresets(list);
        if (list.length > 0) {
          setActiveReport((prev) => {
            if (!prev) {
              setReportSource("preset");
              return list[0];
            }
            const matching = list.find((r) => r.ticker === prev.ticker);
            if (reportSource === "preset" && matching) return matching;
            return prev;
          });
        }
      })
      .catch(() => {});
  }, [lang, isAuthorized]);

  const trackedTickers = useMemo(() => {
    const s = new Set<string>();
    for (const w of watchlist) {
      if (!w.ticker.startsWith("FUND:")) s.add(w.ticker);
    }
    for (const p of positions) {
      if (!p.ticker.startsWith("FUND:") && p.category !== "FUND") s.add(p.ticker);
    }
    if (activeReport && !activeReport.ticker.startsWith("FUND:")) s.add(activeReport.ticker);
    return Array.from(s);
  }, [watchlist, positions, activeReport?.ticker]);

  const refreshQuotes = useCallback(async () => {
    if (!trackedTickers.length) return;
    setIsRefreshingQuotes(true);
    try {
      const data = await fetchBatchQuotes(trackedTickers);
      setQuotes((prev) => ({ ...prev, ...data }));
    } finally {
      setIsRefreshingQuotes(false);
    }
  }, [trackedTickers]);

  useEffect(() => {
    if (!isAuthorized) return;
    void refreshQuotes();
    if (refreshIntervalSec <= 0) return;
    const timer = setInterval(() => void refreshQuotes(), refreshIntervalSec * 1000);
    return () => clearInterval(timer);
  }, [refreshQuotes, refreshIntervalSec, isAuthorized]);

  const presetMap = useMemo(() => {
    const map = new Map<string, AnalysisReport>();
    for (const rep of presets) map.set(rep.ticker.toUpperCase(), rep);
    return map;
  }, [presets]);

  const handleDisplayCurrencyChange = (nextCcy: "HKD" | "USD") => {
    if (nextCcy === displayCurrency) return;
    // Convert stored cash balance seamlessly so total assets stay consistent
    const convertedCash =
      nextCcy === "HKD" ? cashBalance * usdHkdRate : cashBalance / usdHkdRate;
    setCashBalance(Number(convertedCash.toFixed(2)));
    setDisplayCurrency(nextCcy);
  };

  const portfolioSummary = useMemo(() => {
    const enriched = positions.map((p) => {
      const live =
        (p.category === "FUND" ? undefined : quotes[p.ticker]?.price) ??
        p.manualPrice ??
        Math.max(0, p.avgCost);
      const mktVal = live * p.shares;
      const costVal = p.avgCost * p.shares;
      return {
        ticker: p.ticker,
        name: p.name,
        category: p.category || (p.ticker.endsWith(".HK") ? "HK" : "US"),
        currency: p.currency,
        shares: p.shares,
        avg_cost: p.avgCost,
        live_price: live,
        market_value_native: Number(mktVal.toFixed(2)),
        unrealized_pnl_native: Number((mktVal - costVal).toFixed(2)),
        unrealized_pnl_pct:
          costVal > 0 ? Number((((mktVal - costVal) / costVal) * 100).toFixed(2)) : null,
      };
    });
    return {
      display_currency: displayCurrency,
      usd_hkd_rate: usdHkdRate,
      cash_balance: cashBalance,
      watchlist: watchlist.map((w) => w.ticker),
      positions: enriched,
    };
  }, [positions, quotes, cashBalance, watchlist, displayCurrency, usdHkdRate]);

  // Futu-style: Searching or selecting a ticker loads INSTANT market snapshot (0 LLM calls)
  const loadMarketSnapshot = async (rawTicker: string) => {
    const cleaned = rawTicker.trim().toUpperCase();
    if (!cleaned) return;

    setTopSearchOpen(false);
    setErrorMsg(null);

    // If we already have a pre-seeded demo report for this ticker, show it instantly
    const preset = presetMap.get(cleaned);
    if (preset) {
      setActiveReport(preset);
      setReportSource("preset");
      setTickerInput(preset.ticker);
      return;
    }

    setIsLoadingSnapshot(true);
    try {
      const snap = await fetchTickerSnapshot(cleaned, lang, activeStrategy.strategy_id);
      setActiveReport(snap);
      setReportSource("snapshot");
      setTickerInput(snap.ticker);
    } catch (err: unknown) {
      setErrorMsg((err as Error).message || `Ticker '${cleaned}' not found.`);
    } finally {
      setIsLoadingSnapshot(false);
    }
  };

  // On-demand AI Deep Analysis (only triggered when user explicitly clicks the AI Analysis button)
  const runLiveAiAnalysis = async (rawTicker: string) => {
    const ticker = rawTicker.trim().toUpperCase();
    if (!ticker) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setErrorMsg(null);
    setHitlPending(null);
    setHitlCustomNote("");
    setIsStreaming(true);
    setActiveStep(0);
    setLiveStatus(`Starting AI deep analysis for ${ticker}...`);
    setStreamLog([]);

    try {
      await streamLiveAnalysis(
        {
          ticker,
          strategy: activeStrategy,
          language: lang,
          interactiveMode,
          bypassPasscode: passcode,
        },
        {
          onEvent: (event, data) => {
            const node = typeof data.node === "string" ? data.node : undefined;
            if (node && node in NODE_TO_STEP) {
              setActiveStep((prev) => Math.max(prev, NODE_TO_STEP[node]));
            }
            const msg =
              typeof data.message === "string"
                ? data.message
                : typeof data.summary === "string"
                ? data.summary
                : event === "guardrail_check"
                ? `Guardrail ${data.passed ? "PASSED" : "RETRY"} (${data.matched_numbers ?? 0}/${
                    data.checked_numbers ?? 0
                  } numbers)`
                : event;
            setLiveStatus(msg);
            setStreamLog((prev) => [
              ...prev.slice(-12),
              { event, node, message: msg, timestamp: new Date().toLocaleTimeString() },
            ]);
          },
          onHitlInterrupt: (threadId, review) => {
            setHitlPending({ threadId, review });
            setLiveStatus(
              lang === "zh"
                ? `初筛完成（${review.ticker}），请选择深度研判重点后继续...`
                : `Initial scan complete (${review.ticker}) — choose focus to resume...`
            );
          },
          onReportReady: (report) => {
            setHitlPending(null);
            setActiveReport(report);
            setReportSource("live");
            setActiveStep(4);
            setFreshAiTicker(report.ticker);
          },
          onError: (_code, message) => {
            setErrorMsg(message);
          },
        },
        controller.signal
      );
    } catch (err: unknown) {
      if ((err as Error).name !== "AbortError") {
        setErrorMsg((err as Error).message || "Failed to connect to analysis stream.");
      }
    } finally {
      setIsStreaming(false);
    }
  };

  const handleResumeHitl = async (focusKey: string) => {
    if (!hitlPending || isStreaming) return;
    const { threadId, review } = hitlPending;
    const controller = new AbortController();
    abortRef.current = controller;

    setHitlPending(null);
    setErrorMsg(null);
    setIsStreaming(true);
    setActiveStep(2);
    setLiveStatus(
      lang === "zh"
        ? `已收到指令，正从检查点续跑 ${review.ticker} 深度辩论与护栏校验...`
        : `Resuming ${review.ticker} from saved checkpoint...`
    );

    try {
      await resumeLiveAnalysis(
        {
          threadId,
          focusKey,
          customNote: hitlCustomNote.trim(),
        },
        {
          onEvent: (event, data) => {
            const node = typeof data.node === "string" ? data.node : undefined;
            if (node && node in NODE_TO_STEP) {
              setActiveStep((prev) => Math.max(prev, NODE_TO_STEP[node]));
            }
            const msg =
              typeof data.message === "string"
                ? data.message
                : typeof data.summary === "string"
                ? data.summary
                : event;
            setLiveStatus(msg);
            setStreamLog((prev) => [
              ...prev.slice(-12),
              { event, node, message: msg, timestamp: new Date().toLocaleTimeString() },
            ]);
          },
          onReportReady: (report) => {
            setActiveReport(report);
            setReportSource("live");
            setActiveStep(4);
            setFreshAiTicker(report.ticker);
            setHitlCustomNote("");
          },
          onError: (_code, message) => {
            setErrorMsg(message);
          },
        },
        controller.signal
      );
    } catch (err: unknown) {
      if ((err as Error).name !== "AbortError") {
        setErrorMsg((err as Error).message || "Failed to resume analysis from checkpoint.");
      }
    } finally {
      setIsStreaming(false);
    }
  };

  const handleAddWatchlist = (entry: WatchlistEntry) => {
    setWatchlist((prev) =>
      prev.some((w) => w.ticker === entry.ticker) ? prev : [entry, ...prev]
    );
  };

  const handleRemoveWatchlist = (ticker: string) => {
    setWatchlist((prev) => prev.filter((w) => w.ticker !== ticker));
  };

  const handleUpsertPosition = (pos: PortfolioPosition) => {
    setPositions((prev) => {
      const exists = prev.some((p) => p.ticker === pos.ticker);
      return exists ? prev.map((p) => (p.ticker === pos.ticker ? pos : p)) : [pos, ...prev];
    });
  };

  const handleRemovePosition = (ticker: string) => {
    setPositions((prev) => prev.filter((p) => p.ticker !== ticker));
  };

  const isCurrentWatchlisted = activeReport
    ? watchlist.some((w) => w.ticker === activeReport.ticker)
    : false;
  const isSnapshotMode =
    reportSource === "snapshot" ||
    (activeReport !== null && activeReport.bull_case.length === 0 && activeReport.bear_case.length === 0);

  const stepLabels = [
    t(lang, "stepPlanner"),
    t(lang, "stepParallel"),
    t(lang, "stepDebate"),
    t(lang, "stepGuardrail"),
  ];

  if (authChecking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#060d1f] text-slate-300">
        <div className="flex items-center gap-2.5 text-sm font-medium">
          <Loader2 className="h-5 w-5 animate-spin text-cyan-400" />
          <span>{lang === "zh" ? "正在连接投资天才终端..." : "Connecting to InvestGenius..."}</span>
        </div>
      </div>
    );
  }

  if (authState.auth_required && !authState.authenticated) {
    return (
      <LoginGate
        lang={lang}
        onToggleLang={() => setLang((prev) => (prev === "zh" ? "en" : "zh"))}
        onSuccess={(username) =>
          setAuthState({
            auth_required: true,
            authenticated: true,
            username,
            role: "superuser",
          })
        }
      />
    );
  }

  return (
    <div className="flex min-h-screen flex-col">
      {/* Top Futu-Style Tech Header */}
      <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-[#070d1b]/90 backdrop-blur-xl">
        <div className="mx-auto max-w-[1440px] px-4 py-3">
          <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
            {/* Brand + Pro/Lite Mode Switch */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-500 to-emerald-500 text-slate-950 shadow-[0_0_20px_rgba(6,182,212,0.35)]">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h1 className="text-lg font-black tracking-tight text-white">
                      {lang === "zh" ? "投资天才" : "InvestGenius"}
                    </h1>
                    <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-cyan-300 ring-1 ring-cyan-500/30">
                      {lang === "zh" ? "InvestGenius" : "PRO"}
                    </span>
                  </div>
                  <p className="text-[11px] font-medium text-slate-400">
                    {t(lang, "brandSubtitle")}
                  </p>
                </div>
              </div>

              <div className="inline-flex rounded-xl border border-slate-700/80 bg-slate-900 p-0.5">
                <button
                  type="button"
                  onClick={() => setViewMode("lite")}
                  className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                    viewMode === "lite"
                      ? "bg-emerald-500 text-slate-950 shadow-sm"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  <Sparkles className="h-3 w-3" />
                  {t(lang, "modeLite")}
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("pro")}
                  className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                    viewMode === "pro"
                      ? "bg-cyan-500 text-slate-950 shadow-sm"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  <Layers className="h-3 w-3" />
                  {t(lang, "modePro")}
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("dashboard")}
                  className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                    viewMode === "dashboard"
                      ? "bg-sky-500 text-slate-950 shadow-sm"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  <BarChart3 className="h-3 w-3" />
                  {t(lang, "modeDashboard")}
                </button>
              </div>
            </div>

            {/* Futu-style Global Searcher + Strategy + Language */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void loadMarketSnapshot(tickerInput);
              }}
              className="flex flex-1 flex-wrap items-center gap-1.5 xl:flex-nowrap xl:justify-end"
            >
              <div className="relative min-w-[160px] flex-1 xl:max-w-[220px]">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
                <input
                  type="text"
                  value={tickerInput}
                  onFocus={() => setTopSearchOpen(true)}
                  onBlur={() => setTimeout(() => setTopSearchOpen(false), 180)}
                  onChange={(e) => {
                    setTickerInput(e.target.value);
                    setTopSearchOpen(true);
                  }}
                  placeholder={t(lang, "searchPlaceholder")}
                  className="w-full rounded-xl border border-slate-700 bg-slate-900/90 py-2 pl-9 pr-3 text-xs text-white placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
                />

                {/* Autocomplete dropdown */}
                {topSearchOpen && tickerInput.trim().length > 0 && (
                  <div className="absolute left-0 right-0 top-11 z-40 max-h-72 overflow-y-auto rounded-xl border border-slate-700 bg-slate-950 shadow-2xl">
                    {isTopSearching ? (
                      <div className="p-3 text-center text-xs text-slate-400">
                        {lang === "zh" ? "搜索中..." : "Searching..."}
                      </div>
                    ) : topSearchResults.length === 0 ? (
                      <div className="p-3 text-center text-xs text-slate-500">
                        {lang === "zh"
                          ? "按回车直接查询该代码行情"
                          : "Press Enter to look up this ticker directly"}
                      </div>
                    ) : (
                      topSearchResults.map((item) => {
                        const inWl = watchlist.some((w) => w.ticker === item.symbol);
                        return (
                          <div
                            key={item.symbol}
                            className="flex items-center justify-between gap-2 border-b border-slate-800/80 px-3 py-2 text-xs last:border-b-0 hover:bg-slate-900"
                          >
                            <button
                              type="button"
                              onMouseDown={(e) => e.preventDefault()}
                              onClick={() => void loadMarketSnapshot(item.symbol)}
                              className="min-w-0 flex-1 text-left"
                            >
                              <div className="flex items-center gap-2">
                                <span className="font-mono font-bold text-white">
                                  {item.symbol}
                                </span>
                                <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                                  {item.asset_type}
                                </span>
                                {item.exchange && (
                                  <span className="text-[10px] text-slate-500">
                                    {item.exchange}
                                  </span>
                                )}
                              </div>
                              <div className="truncate text-[11px] text-slate-400">
                                {item.name}
                              </div>
                            </button>
                            <button
                              type="button"
                              onMouseDown={(e) => e.preventDefault()}
                              onClick={() =>
                                handleAddWatchlist({
                                  ticker: item.symbol,
                                  name: item.name,
                                  asset_type: item.asset_type,
                                })
                              }
                              className={`shrink-0 rounded-lg px-2 py-1 text-[11px] font-semibold ${
                                inWl
                                  ? "bg-amber-500/15 text-amber-300"
                                  : "bg-cyan-500/15 text-cyan-300 hover:bg-cyan-500/25"
                              }`}
                            >
                              {inWl ? "★" : "+ 自选"}
                            </button>
                          </div>
                        );
                      })
                    )}
                  </div>
                )}
              </div>

              <select
                value={activeStrategy.strategy_id}
                onChange={(e) => {
                  const chosen = strategies.find((s) => s.strategy_id === e.target.value);
                  if (chosen) setActiveStrategy(chosen);
                }}
                className="rounded-xl border border-slate-700 bg-slate-900/90 px-3 py-2 text-xs font-semibold text-slate-200 focus:border-cyan-500 focus:outline-none"
              >
                {strategies.map((s) => (
                  <option key={s.strategy_id} value={s.strategy_id}>
                    {s.name[lang]}
                  </option>
                ))}
              </select>

              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900/90 px-3 py-2 text-xs font-semibold text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300"
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                {t(lang, "customizeRules")}
              </button>

              <button
                type="submit"
                disabled={isLoadingSnapshot || !tickerInput.trim()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-800 px-4 py-2 text-xs font-bold text-cyan-300 ring-1 ring-cyan-500/40 transition hover:bg-slate-700 disabled:opacity-50"
              >
                {isLoadingSnapshot && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {t(lang, "analyzeBtn")}
              </button>

              <button
                type="button"
                onClick={() => setTheme((prev) => (prev === "blue" ? "light" : "blue"))}
                title={theme === "blue" ? "Switch to Light Mode" : "Switch to Ocean Blue Mode"}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-800 px-2.5 py-2 text-xs font-bold text-slate-200 hover:bg-slate-700"
              >
                {theme === "blue" ? <Sun className="h-3.5 w-3.5 text-amber-400" /> : <Moon className="h-3.5 w-3.5 text-sky-500" />}
                <span>{theme === "blue" ? (lang === "zh" ? "浅色" : "Light") : (lang === "zh" ? "深海蓝" : "Blue")}</span>
              </button>

              <button
                type="button"
                onClick={() => setSettingsOpen(true)}
                title={lang === "zh" ? "平台设置" : "Settings"}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-800 px-2.5 py-2 text-xs font-bold text-slate-200 hover:bg-slate-700"
              >
                <Settings className="h-3.5 w-3.5" />
                <span>{lang === "zh" ? "设置" : "Settings"}</span>
              </button>

              {authState.auth_required && authState.authenticated && (
                <button
                  type="button"
                  onClick={async () => {
                    await logoutAccount();
                    setAuthState((prev) => ({ ...prev, authenticated: false, username: null }));
                  }}
                  title={lang === "zh" ? "退出登录" : "Sign Out"}
                  className="inline-flex items-center gap-1 rounded-xl border border-rose-500/30 bg-rose-500/10 px-2.5 py-2 text-xs font-bold text-rose-300 hover:bg-rose-500/20"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  <span>{lang === "zh" ? "退出" : "Logout"}</span>
                </button>
              )}

              <button
                type="button"
                onClick={() => setLang((prev) => (prev === "en" ? "zh" : "en"))}
                className="rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-bold text-slate-200 hover:bg-slate-700"
              >
                {lang === "en" ? "中文" : "EN"}
              </button>
            </form>
          </div>

          {/* Quick-Pick Preset Pills */}
          <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-slate-800/80 pt-2">
            <span className="text-[11px] font-semibold text-slate-500">
              {t(lang, "quickPicksLabel")}
            </span>
            {PRESET_PILLS.map((pill) => {
              const selected = activeReport?.ticker === pill.ticker && reportSource === "preset";
              return (
                <button
                  key={pill.ticker}
                  type="button"
                  onClick={() => void loadMarketSnapshot(pill.ticker)}
                  className={`rounded-full px-3 py-1 font-mono text-[11px] font-bold transition ${
                    selected
                      ? "bg-cyan-500 text-slate-950 shadow-[0_0_12px_rgba(6,182,212,0.4)]"
                      : "bg-slate-900 text-slate-300 ring-1 ring-slate-800 hover:ring-cyan-500/40"
                  }`}
                >
                  {pill.label}
                </button>
              );
            })}
          </div>
        </div>
      </header>

      {/* Main Terminal Grid or Full-Width Portfolio Dashboard */}
      {viewMode === "dashboard" ? (
        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-5">
          <PortfolioDashboard
            lang={lang}
            positions={positions}
            quotes={quotes}
            isRefreshingQuotes={isRefreshingQuotes}
            onRefreshQuotes={() => void refreshQuotes()}
            usdHkdRate={usdHkdRate}
            displayCurrency={displayCurrency}
            onDisplayCurrencyChange={handleDisplayCurrencyChange}
            cashBalance={cashBalance}
            onCashBalanceChange={setCashBalance}
            onUpsertPosition={handleUpsertPosition}
            onRemovePosition={handleRemovePosition}
            onResetToFutuSnapshot={() => {
              void fetchPrivatePortfolio().then((res) => {
                if (res.enabled && Array.isArray(res.positions) && res.positions.length > 0) {
                  setPositions(res.positions);
                  if (Array.isArray(res.watchlist)) setWatchlist(res.watchlist);
                  if (typeof res.cash_hkd === "number") setCashBalance(res.cash_hkd);
                } else {
                  setPositions(DEMO_POSITIONS);
                  setWatchlist(DEMO_WATCHLIST);
                  setCashBalance(DEMO_CASH_HKD);
                }
                setDisplayCurrency("HKD");
              });
            }}
            onInspectTicker={(sym) => {
              setViewMode("pro");
              void loadMarketSnapshot(sym);
            }}
          />
        </main>
      ) : (
      <main className="mx-auto grid w-full max-w-[1440px] flex-1 grid-cols-1 gap-5 px-4 py-5 lg:grid-cols-[320px_minmax(0,1fr)]">
        <WatchlistPortfolioPanel
          lang={lang}
          activeTicker={activeReport?.ticker}
          activePrice={activeReport?.current_price}
          activeCurrency={activeReport?.currency}
          watchlist={watchlist}
          onAddWatchlist={handleAddWatchlist}
          onRemoveWatchlist={handleRemoveWatchlist}
          onSelectTicker={(sym) => void loadMarketSnapshot(sym)}
          quotes={quotes}
          isRefreshingQuotes={isRefreshingQuotes}
          onRefreshQuotes={() => void refreshQuotes()}
          usdHkdRate={usdHkdRate}
          displayCurrency={displayCurrency}
          onDisplayCurrencyChange={handleDisplayCurrencyChange}
          cashBalance={cashBalance}
          onCashBalanceChange={setCashBalance}
          positions={positions}
          onUpsertPosition={handleUpsertPosition}
          onRemovePosition={handleRemovePosition}
        />

        <div className="min-w-0 space-y-5">
          {/* Loading snapshot banner */}
          {isLoadingSnapshot && (
            <div className="flex items-center gap-2 rounded-2xl border border-cyan-500/30 bg-cyan-950/30 px-4 py-3 text-xs text-cyan-200">
              <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
              <span>
                {lang === "zh"
                  ? "正在加载实时行情、财报与最新资讯（0 AI 消耗）..."
                  : "Loading live quote, fundamentals & recent news (0 LLM calls)..."}
              </span>
            </div>
          )}

          {/* HITL Boss Focus Confirmation Card (LangGraph Checkpoint Pause) */}
          {hitlPending && (
            <div className="rounded-2xl border border-amber-500/45 bg-amber-950/25 p-4 backdrop-blur-md">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-bold text-amber-300">
                  {lang === "zh"
                    ? `⏸️ 初筛完成 · ${hitlPending.review.ticker} (${hitlPending.review.current_price} ${hitlPending.review.currency} · 综合分 ${hitlPending.review.composite_score}) — 请选择本次深度分析重点`
                    : `⏸️ Initial Scan Complete · ${hitlPending.review.ticker} (${hitlPending.review.current_price} ${hitlPending.review.currency} · Score ${hitlPending.review.composite_score}) — Choose Analysis Focus`}
                </div>
                <button
                  type="button"
                  onClick={() => setHitlPending(null)}
                  className="text-[11px] text-slate-400 hover:text-slate-200"
                >
                  {lang === "zh" ? "取消" : "Dismiss"}
                </button>
              </div>
              <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
                {hitlPending.review.options.map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => void handleResumeHitl(opt.key)}
                    className="rounded-xl border border-amber-500/35 bg-slate-900/80 p-3 text-left transition hover:border-cyan-400 hover:bg-slate-800/90"
                  >
                    <div className="text-xs font-bold text-white">{opt.label}</div>
                    <div className="mt-1 text-[11px] leading-snug text-slate-300">
                      {opt.description}
                    </div>
                  </button>
                ))}
              </div>
              <div className="mt-2.5 flex items-center gap-2">
                <input
                  type="text"
                  value={hitlCustomNote}
                  onChange={(e) => setHitlCustomNote(e.target.value)}
                  placeholder={
                    lang === "zh"
                      ? "可选：补充一句你的特别要求（如：重点看下季度财报风险或分红稳定性），再点击上方任一卡片续跑..."
                      : "Optional: add a custom note (e.g., focus on Q4 margin guidance), then click any option above..."
                  }
                  className="flex-1 rounded-xl border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-400 focus:outline-none"
                />
              </div>
            </div>
          )}

          {/* Live SSE Execution Banner */}
          {isStreaming && (
            <div className="rounded-2xl border border-cyan-500/35 bg-cyan-950/30 p-4 backdrop-blur-md">
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {stepLabels.map((label, idx) => {
                  const done = activeStep > idx;
                  const current = activeStep === idx;
                  return (
                    <div
                      key={label}
                      className={`flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold ${
                        done
                          ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/30"
                          : current
                          ? "bg-cyan-500 text-slate-950 font-bold"
                          : "bg-slate-900/70 text-slate-500"
                      }`}
                    >
                      {done ? (
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                      ) : current ? (
                        <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
                      ) : (
                        <span className="h-2 w-2 rounded-full bg-slate-600" />
                      )}
                      <span className="truncate">{label}</span>
                    </div>
                  );
                })}
              </div>
              <div className="mt-2.5 flex items-center justify-between text-xs text-cyan-200">
                <span className="font-medium">{liveStatus}</span>
                <span className="font-mono text-[11px] text-cyan-400">
                  {streamLog.length} SSE events
                </span>
              </div>
            </div>
          )}

          {/* Error Banner */}
          {errorMsg && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-rose-500/35 bg-rose-950/40 px-4 py-3 text-xs text-rose-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Dashboard Report */}
          {activeReport ? (
            <div className="space-y-5">
              <ValuationThermometer
                report={activeReport}
                liveQuote={quotes[activeReport.ticker]}
                lang={lang}
                isPreset={reportSource === "preset"}
                isSnapshot={isSnapshotMode}
                isWatchlisted={isCurrentWatchlisted}
                onToggleWatchlist={() =>
                  isCurrentWatchlisted
                    ? handleRemoveWatchlist(activeReport.ticker)
                    : handleAddWatchlist({
                        ticker: activeReport.ticker,
                        name: activeReport.name,
                        asset_type: activeReport.asset_type,
                      })
                }
                onRunAiAnalysis={() => void runLiveAiAnalysis(activeReport.ticker)}
                interactiveMode={interactiveMode}
                onToggleInteractiveMode={setInteractiveMode}
                hasAiReport={!isSnapshotMode}
                isFreshAiReport={freshAiTicker === activeReport.ticker}
                onOpenAiReport={() => {
                  setAiReportModalOpen(true);
                  setFreshAiTicker(null);
                }}
                isLoading={isStreaming}
              />

              {viewMode === "pro" && <ProMetricsPanel report={activeReport} lang={lang} />}

              <CompounderCards
                cards={activeReport.compounder_cards}
                assetType={activeReport.asset_type}
                lang={lang}
              />

              <PriceRangeChart report={activeReport} lang={lang} />

              {/* If Snapshot mode: show On-Demand AI CTA + Raw Latest News instead of empty Debate */}
              {isSnapshotMode ? (
                <>
                  <section className="vg-cta-banner p-5">
                    <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
                      <div className="space-y-1">
                        <h3 className="flex items-center gap-2 text-sm font-bold text-white">
                          <Sparkles className="h-4 w-4 text-cyan-400" />
                          {t(lang, "snapshotCtaTitle")}
                        </h3>
                        <p className="text-xs text-slate-300">{t(lang, "snapshotCtaDesc")}</p>
                      </div>
                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <label
                          className="inline-flex cursor-pointer select-none items-center gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/80 px-2.5 py-2 text-[11px] font-medium text-slate-300 hover:border-amber-500/50"
                          title={
                            lang === "zh"
                              ? "开启后，初筛完行情与新闻会先暂停，由你指定本次分析重点后再接着生成报告"
                              : "Pause after initial scan so you can pick the analytical focus before generating the report"
                          }
                        >
                          <input
                            type="checkbox"
                            checked={interactiveMode}
                            onChange={(e) => setInteractiveMode(e.target.checked)}
                            className="h-3.5 w-3.5 accent-amber-400"
                          />
                          <span>{lang === "zh" ? "指定分析重点" : "Custom Focus"}</span>
                        </label>
                        <button
                          type="button"
                          onClick={() => void runLiveAiAnalysis(activeReport.ticker)}
                          disabled={isStreaming}
                          className="shrink-0 inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-cyan-500 to-emerald-500 px-4 py-2.5 text-xs font-extrabold text-slate-950 shadow-[0_0_20px_rgba(6,182,212,0.35)] transition hover:brightness-110 disabled:opacity-50"
                        >
                          {isStreaming ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Sparkles className="h-3.5 w-3.5" />
                          )}
                          {t(lang, "runAiBtn")}
                        </button>
                      </div>
                    </div>
                  </section>

                  {activeReport.news_items.length > 0 && (
                    <NewsSummaryPanel
                      ticker={activeReport.ticker}
                      name={activeReport.name}
                      newsItems={activeReport.news_items}
                      lang={lang}
                      passcode={passcode}
                    />
                  )}
                </>
              ) : (
                <>
                  <BullBearDebate
                    bullCase={activeReport.bull_case}
                    bearCase={activeReport.bear_case}
                    crossNotes={activeReport.cross_verification_notes}
                    lang={lang}
                  />

                  <RiskRadar events={activeReport.risk_radar} lang={lang} />

                  {activeReport.news_items.length > 0 && (
                    <NewsSummaryPanel
                      ticker={activeReport.ticker}
                      name={activeReport.name}
                      newsItems={activeReport.news_items}
                      lang={lang}
                      passcode={passcode}
                    />
                  )}

                  <AgentTraceDrawer
                    report={activeReport}
                    lang={lang}
                    defaultOpen={viewMode === "pro"}
                  />
                </>
              )}
            </div>
          ) : (
            <div className="vg-card p-12 text-center">
              <ShieldCheck className="mx-auto h-10 w-10 text-cyan-400" />
              <h2 className="mt-3 text-base font-bold text-white">
                {t(lang, "emptyStateTitle")}
              </h2>
              <p className="mx-auto mt-1.5 max-w-xl text-xs leading-relaxed text-slate-400">
                {t(lang, "emptyStateDesc")}
              </p>
            </div>
          )}
        </div>
      </main>
      )}

      {/* Compliance Footer */}
      <footer className="border-t border-slate-800/80 bg-[#070d1b] py-4 text-center text-xs text-slate-500">
        <div className="mx-auto max-w-[1440px] px-4">{t(lang, "disclaimer")}</div>
      </footer>

      <StrategyDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        strategy={activeStrategy}
        onChange={setActiveStrategy}
        onReset={() => {
          const orig = strategies.find((s) => s.strategy_id === activeStrategy.strategy_id);
          if (orig) setActiveStrategy(orig);
        }}
        passcode={passcode}
        onPasscodeChange={setPasscode}
        lang={lang}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        lang={lang}
        onLangChange={setLang}
        theme={theme}
        onThemeChange={setTheme}
        viewMode={viewMode}
        onViewModeChange={setViewMode}
        displayCurrency={displayCurrency}
        onDisplayCurrencyChange={handleDisplayCurrencyChange}
        refreshIntervalSec={refreshIntervalSec}
        onRefreshIntervalChange={setRefreshIntervalSec}
        passcode={passcode}
        onPasscodeChange={setPasscode}
        onClearLocalData={() => {
          setWatchlist(DEFAULT_WATCHLIST);
          setPositions([]);
          setCashBalance(displayCurrency === "HKD" ? 50000 : 10000);
        }}
      />

      <ResearchChatbot
        lang={lang}
        activeReport={activeReport}
        portfolioSummary={portfolioSummary}
        passcode={passcode}
      />

      <AnalysisReportModal
        open={aiReportModalOpen}
        onClose={() => setAiReportModalOpen(false)}
        report={activeReport}
        lang={lang}
        streamLog={streamLog}
        isFresh={freshAiTicker !== null && activeReport?.ticker === freshAiTicker}
      />
    </div>
  );
}
