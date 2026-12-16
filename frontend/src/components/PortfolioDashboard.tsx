import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  BarChart3,
  Edit3,
  PieChart as PieChartIcon,
  Plus,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
  TrendingDown,
  TrendingUp,
  Wallet,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Language, PortfolioPosition, QuoteItem } from "../types/report";

interface Props {
  lang: Language;
  positions: PortfolioPosition[];
  quotes: Record<string, QuoteItem>;
  isRefreshingQuotes: boolean;
  onRefreshQuotes: () => void;
  usdHkdRate: number;
  displayCurrency: "HKD" | "USD";
  onDisplayCurrencyChange: (ccy: "HKD" | "USD") => void;
  cashBalance: number;
  onCashBalanceChange: (val: number) => void;
  onUpsertPosition: (pos: PortfolioPosition) => void;
  onRemovePosition: (ticker: string) => void;
  onResetToFutuSnapshot: () => void;
  onInspectTicker: (ticker: string) => void;
}

const CHART_COLORS = [
  "#06b6d4", // cyan
  "#10b981", // emerald
  "#3b82f6", // blue
  "#8b5cf6", // violet
  "#f59e0b", // amber
  "#ec4899", // pink
  "#14b8a6", // teal
  "#f97316", // orange
  "#6366f1", // indigo
  "#84cc16", // lime
  "#64748b", // slate
];

function toDisplayCurrency(
  amount: number,
  fromCcy: string,
  targetCcy: "HKD" | "USD",
  usdHkdRate: number
): number {
  const src = fromCcy.toUpperCase() === "HKD" ? "HKD" : "USD";
  if (src === targetCcy) return amount;
  if (src === "USD" && targetCcy === "HKD") return amount * usdHkdRate;
  return amount / usdHkdRate;
}

function inferCategory(pos: PortfolioPosition): "US" | "HK" | "FUND" {
  if (pos.category) return pos.category;
  if (pos.ticker.startsWith("FUND:")) return "FUND";
  if (pos.ticker.endsWith(".HK") || pos.currency.toUpperCase() === "HKD") return "HK";
  return "US";
}

function fmtMoney(val: number, ccy: string, signed = false): string {
  const prefix = signed ? (val > 0 ? "+" : val < 0 ? "-" : "") : val < 0 ? "-" : "";
  const abs = Math.abs(val);
  return `${prefix}${ccy === "HKD" ? "HK$" : "$"}${abs.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export const PortfolioDashboard: React.FC<Props> = ({
  lang,
  positions,
  quotes,
  isRefreshingQuotes,
  onRefreshQuotes,
  usdHkdRate,
  displayCurrency,
  onDisplayCurrencyChange,
  cashBalance,
  onCashBalanceChange,
  onUpsertPosition,
  onRemovePosition,
  onResetToFutuSnapshot,
  onInspectTicker,
}) => {
  const isZh = lang === "zh";
  const [pieMode, setPieMode] = useState<"holding" | "category">("holding");
  const [filterCat, setFilterCat] = useState<"ALL" | "US" | "HK" | "FUND">("ALL");
  const [sortBy, setSortBy] = useState<"value" | "pnl" | "day">("value");
  const [showForm, setShowForm] = useState(false);

  // Add / Edit form state
  const [fTicker, setFTicker] = useState("");
  const [fName, setFName] = useState("");
  const [fCategory, setFCategory] = useState<"US" | "HK" | "FUND">("US");
  const [fCurrency, setFCurrency] = useState<"USD" | "HKD">("USD");
  const [fShares, setFShares] = useState("");
  const [fAvgCost, setFAvgCost] = useState("");
  const [fManualPrice, setFManualPrice] = useState("");

  const metrics = useMemo(() => {
    let totalMarketValue = 0;
    let totalCostBasis = 0;
    let totalPnl = 0;
    let totalDayPnl = 0;

    const categoryTotals: Record<"US" | "HK" | "FUND", number> = { US: 0, HK: 0, FUND: 0 };
    const categoryCounts: Record<"US" | "HK" | "FUND", number> = { US: 0, HK: 0, FUND: 0 };

    const rows = positions.map((pos) => {
      const cat = inferCategory(pos);
      const q = cat === "FUND" ? undefined : quotes[pos.ticker];
      const isLiveQuote = q?.price !== null && q?.price !== undefined;
      const nativeCcy = (
        (isLiveQuote && q?.currency) ||
        pos.currency ||
        (cat === "US" ? "USD" : "HKD")
      ).toUpperCase();
      const livePrice = q?.price ?? pos.manualPrice ?? Math.max(0, pos.avgCost);

      const mktValNative = livePrice * pos.shares;
      const costValNative = pos.avgCost * pos.shares;
      const pnlNative = mktValNative - costValNative;
      const isHouseMoney = pos.avgCost <= 0;
      const pnlPct = !isHouseMoney && costValNative > 0 ? (pnlNative / costValNative) * 100 : null;

      const dayPnlNative =
        cat === "FUND"
          ? pos.manualDayPnl ?? 0
          : (q?.change ?? 0) * pos.shares;
      const dayPct = q?.change_pct ?? null;

      const mktValDisp = toDisplayCurrency(mktValNative, nativeCcy, displayCurrency, usdHkdRate);
      const costValDisp = toDisplayCurrency(costValNative, nativeCcy, displayCurrency, usdHkdRate);
      const pnlDisp = mktValDisp - costValDisp;
      const dayPnlDisp = toDisplayCurrency(dayPnlNative, nativeCcy, displayCurrency, usdHkdRate);

      totalMarketValue += mktValDisp;
      totalCostBasis += costValDisp;
      totalPnl += pnlDisp;
      totalDayPnl += dayPnlDisp;
      categoryTotals[cat] += mktValDisp;
      categoryCounts[cat] += 1;

      return {
        ...pos,
        cat,
        nativeCcy,
        livePrice,
        isLiveQuote,
        mktValNative,
        costValNative,
        pnlNative,
        isHouseMoney,
        pnlPct,
        dayPnlNative,
        dayPct,
        mktValDisp,
        pnlDisp,
        dayPnlDisp,
      };
    });

    const totalAssets = totalMarketValue + cashBalance;
    const rowsWithWeight = rows.map((r) => ({
      ...r,
      weightPct: totalAssets > 0 ? (r.mktValDisp / totalAssets) * 100 : 0,
    }));

    const sortedByValue = [...rowsWithWeight].sort((a, b) => b.mktValDisp - a.mktValDisp);
    const topHolding = sortedByValue[0] ?? null;

    // Pie data: top 8 holdings + "Other"
    const holdingPieData = (() => {
      const top = sortedByValue.slice(0, 8).map((r) => ({
        name: r.cat === "FUND" ? (isZh ? "生物科技基金" : "Biotech Fund") : r.ticker,
        fullName: r.name,
        value: Number(r.mktValDisp.toFixed(2)),
        weightPct: Number(r.weightPct.toFixed(1)),
      }));
      const rest = sortedByValue.slice(8);
      if (rest.length > 0) {
        const restVal = rest.reduce((acc, r) => acc + r.mktValDisp, 0);
        const restWeight = rest.reduce((acc, r) => acc + r.weightPct, 0);
        top.push({
          name: isZh ? `其他 (${rest.length})` : `Other (${rest.length})`,
          fullName: rest.map((r) => r.ticker).join(", "),
          value: Number(restVal.toFixed(2)),
          weightPct: Number(restWeight.toFixed(1)),
        });
      }
      return top;
    })();

    const categoryPieData = [
      {
        name: isZh ? "美股" : "US Equities/ETFs",
        fullName: isZh ? `美股 (${categoryCounts.US} 支)` : `US (${categoryCounts.US})`,
        value: Number(categoryTotals.US.toFixed(2)),
        weightPct: totalAssets > 0 ? Number(((categoryTotals.US / totalAssets) * 100).toFixed(1)) : 0,
      },
      {
        name: isZh ? "港股" : "HK Equities/ETFs",
        fullName: isZh ? `港股 (${categoryCounts.HK} 支)` : `HK (${categoryCounts.HK})`,
        value: Number(categoryTotals.HK.toFixed(2)),
        weightPct: totalAssets > 0 ? Number(((categoryTotals.HK / totalAssets) * 100).toFixed(1)) : 0,
      },
      {
        name: isZh ? "基金" : "Mutual Funds",
        fullName: isZh ? `基金 (${categoryCounts.FUND} 支)` : `Funds (${categoryCounts.FUND})`,
        value: Number(categoryTotals.FUND.toFixed(2)),
        weightPct: totalAssets > 0 ? Number(((categoryTotals.FUND / totalAssets) * 100).toFixed(1)) : 0,
      },
      {
        name: isZh ? "现金" : "Cash",
        fullName: isZh ? "可用现金" : "Available Cash",
        value: Number(cashBalance.toFixed(2)),
        weightPct: totalAssets > 0 ? Number(((cashBalance / totalAssets) * 100).toFixed(1)) : 0,
      },
    ].filter((d) => d.value > 0);

    // P&L Bar Chart data (sorted descending by P&L)
    const pnlBarData = [...rowsWithWeight]
      .sort((a, b) => b.pnlDisp - a.pnlDisp)
      .map((r) => ({
        label: r.cat === "FUND" ? (isZh ? "生物科技基金" : "Biotech Fund") : r.ticker,
        fullName: r.name,
        pnl: Number(r.pnlDisp.toFixed(2)),
        nativePnl: fmtMoney(r.pnlNative, r.nativeCcy, true),
        isHouseMoney: r.isHouseMoney,
      }));

    const houseMoneyRows = rowsWithWeight.filter((r) => r.isHouseMoney);
    const drawdownRows = [...rowsWithWeight]
      .filter((r) => r.pnlDisp < 0)
      .sort((a, b) => a.pnlDisp - b.pnlDisp)
      .slice(0, 3);

    const totalReturnPct = totalCostBasis > 0 ? (totalPnl / totalCostBasis) * 100 : 0;
    const dayReturnPct = totalMarketValue > 0 ? (totalDayPnl / totalMarketValue) * 100 : 0;

    return {
      rows: rowsWithWeight,
      totalAssets,
      totalMarketValue,
      totalCostBasis,
      totalPnl,
      totalReturnPct,
      totalDayPnl,
      dayReturnPct,
      categoryTotals,
      categoryCounts,
      topHolding,
      holdingPieData,
      categoryPieData,
      pnlBarData,
      houseMoneyRows,
      drawdownRows,
    };
  }, [positions, quotes, displayCurrency, usdHkdRate, cashBalance, isZh]);

  const filteredRows = useMemo(() => {
    const base =
      filterCat === "ALL" ? metrics.rows : metrics.rows.filter((r) => r.cat === filterCat);
    return [...base].sort((a, b) => {
      if (sortBy === "pnl") return b.pnlDisp - a.pnlDisp;
      if (sortBy === "day") return b.dayPnlDisp - a.dayPnlDisp;
      return b.mktValDisp - a.mktValDisp;
    });
  }, [metrics.rows, filterCat, sortBy]);

  const activePieData = pieMode === "holding" ? metrics.holdingPieData : metrics.categoryPieData;

  const openEditForm = (pos?: PortfolioPosition) => {
    if (pos) {
      setFTicker(pos.ticker);
      setFName(pos.name);
      const cat = inferCategory(pos);
      setFCategory(cat);
      setFCurrency(pos.currency.toUpperCase() === "HKD" ? "HKD" : "USD");
      setFShares(String(pos.shares));
      setFAvgCost(String(pos.avgCost));
      setFManualPrice(pos.manualPrice !== undefined ? String(pos.manualPrice) : "");
    } else {
      setFTicker("");
      setFName("");
      setFCategory("US");
      setFCurrency("USD");
      setFShares("");
      setFAvgCost("");
      setFManualPrice("");
    }
    setShowForm(true);
  };

  const handleSaveForm = (e: React.FormEvent) => {
    e.preventDefault();
    const sym = fTicker.trim().toUpperCase();
    const shares = parseFloat(fShares);
    const avgCost = parseFloat(fAvgCost);
    const manualPrice = fManualPrice.trim() ? parseFloat(fManualPrice) : undefined;
    if (!sym || Number.isNaN(shares) || shares <= 0 || Number.isNaN(avgCost)) return;

    onUpsertPosition({
      ticker: sym,
      name: fName.trim() || sym,
      shares,
      avgCost,
      currency: fCurrency,
      category: fCategory,
      manualPrice: manualPrice !== undefined && !Number.isNaN(manualPrice) ? manualPrice : undefined,
    });
    setShowForm(false);
  };

  return (
    <div className="space-y-5">
      {/* Header Control Bar */}
      <div className="vg-card flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-500/20 to-emerald-500/20 text-cyan-400 ring-1 ring-cyan-500/30">
            <BarChart3 className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-extrabold text-white">
                {isZh ? "持仓数据可视化监控看板" : "Portfolio Visualization & Monitoring Dashboard"}
              </h2>
              <span className="rounded-md bg-cyan-500/15 px-2 py-0.5 font-mono text-[10px] font-bold text-cyan-300 ring-1 ring-cyan-500/30">
                1 USD = {usdHkdRate.toFixed(4)} HKD
              </span>
            </div>
            <p className="text-xs text-slate-400">
              {isZh
                ? `实时追踪 ${metrics.categoryCounts.US} 支美股 + ${metrics.categoryCounts.HK} 支港股 + ${metrics.categoryCounts.FUND} 支基金，支持摊薄负成本与跨币种汇率自动折算`
                : `Live tracking ${metrics.categoryCounts.US} US + ${metrics.categoryCounts.HK} HK + ${metrics.categoryCounts.FUND} Fund holdings with FX conversion`}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onDisplayCurrencyChange(displayCurrency === "HKD" ? "USD" : "HKD")}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-bold text-cyan-300 hover:border-cyan-500/50"
          >
            <ArrowLeftRight className="h-3.5 w-3.5" />
            {isZh ? `计价币种: ${displayCurrency}` : `Currency: ${displayCurrency}`}
          </button>

          <button
            type="button"
            onClick={onRefreshQuotes}
            disabled={isRefreshingQuotes}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-semibold text-slate-200 hover:border-cyan-500/50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isRefreshingQuotes ? "animate-spin text-cyan-400" : ""}`} />
            {isZh ? "刷新实时行情" : "Refresh Quotes"}
          </button>

          <button
            type="button"
            onClick={() => openEditForm()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-500 px-3 py-2 text-xs font-extrabold text-slate-950 hover:bg-cyan-400"
          >
            <Plus className="h-3.5 w-3.5" />
            {isZh ? "新增/调整持仓" : "Add Position"}
          </button>

          <button
            type="button"
            onClick={() => {
              if (
                window.confirm(
                  isZh
                    ? "确定重置为截图导入的 14 笔富途最新持仓吗？"
                    : "Reset portfolio to your 14 imported Futu holdings?"
                )
              ) {
                onResetToFutuSnapshot();
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-semibold text-slate-400 hover:text-white"
            title={isZh ? "恢复截图导入的富途持仓" : "Restore Futu snapshot"}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {isZh ? "同步富途快照" : "Restore Snapshot"}
          </button>
        </div>
      </div>

      {/* KPI Strip (5 Cards) */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-5">
        <div className="vg-card p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold text-slate-400">
            <span>{isZh ? `总资产 (${displayCurrency})` : `Total Assets (${displayCurrency})`}</span>
            <Wallet className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-2 font-mono text-2xl font-black tabular-nums text-white">
            {fmtMoney(metrics.totalAssets, displayCurrency)}
          </div>
          <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-slate-400">
            <span>{isZh ? "现金:" : "Cash:"}</span>
            <input
              type="number"
              step="0.01"
              value={cashBalance}
              onChange={(e) => onCashBalanceChange(Math.max(0, parseFloat(e.target.value) || 0))}
              className="w-20 rounded border border-slate-700 bg-slate-950/70 px-1.5 py-0.5 font-mono text-[11px] text-slate-200"
            />
            <span className="font-mono text-[10px]">{displayCurrency}</span>
          </div>
        </div>

        <div className="vg-card p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold text-slate-400">
            <span>{isZh ? "证券 + 基金总市值" : "Holdings Market Value"}</span>
            <PieChartIcon className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-2 font-mono text-2xl font-black tabular-nums text-white">
            {fmtMoney(metrics.totalMarketValue, displayCurrency)}
          </div>
          <div className="mt-1.5 text-[11px] text-slate-400">
            {isZh
              ? `共 ${positions.length} 笔（${metrics.categoryCounts.US} 美 · ${metrics.categoryCounts.HK} 港 · ${metrics.categoryCounts.FUND} 基金）`
              : `${positions.length} total (${metrics.categoryCounts.US} US · ${metrics.categoryCounts.HK} HK · ${metrics.categoryCounts.FUND} Fund)`}
          </div>
        </div>

        <div className="vg-card p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold text-slate-400">
            <span>{isZh ? "持仓累计盈亏" : "Total Unrealized P&L"}</span>
            {metrics.totalPnl >= 0 ? (
              <TrendingUp className="h-4 w-4 text-emerald-400" />
            ) : (
              <TrendingDown className="h-4 w-4 text-rose-400" />
            )}
          </div>
          <div
            className={`mt-2 font-mono text-2xl font-black tabular-nums ${
              metrics.totalPnl >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {fmtMoney(metrics.totalPnl, displayCurrency, true)}
          </div>
          <div
            className={`mt-1.5 font-mono text-xs font-bold ${
              metrics.totalReturnPct >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {metrics.totalReturnPct >= 0 ? "+" : ""}
            {metrics.totalReturnPct.toFixed(2)}% {isZh ? "累计收益率" : "overall"}
          </div>
        </div>

        <div className="vg-card p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold text-slate-400">
            <span>{isZh ? "今日实时盈亏" : "Day P&L"}</span>
            {metrics.totalDayPnl >= 0 ? (
              <TrendingUp className="h-4 w-4 text-emerald-400" />
            ) : (
              <TrendingDown className="h-4 w-4 text-rose-400" />
            )}
          </div>
          <div
            className={`mt-2 font-mono text-2xl font-black tabular-nums ${
              metrics.totalDayPnl >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {fmtMoney(metrics.totalDayPnl, displayCurrency, true)}
          </div>
          <div
            className={`mt-1.5 font-mono text-xs font-bold ${
              metrics.dayReturnPct >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {metrics.dayReturnPct >= 0 ? "+" : ""}
            {metrics.dayReturnPct.toFixed(2)}% {isZh ? "今日涨跌幅" : "today"}
          </div>
        </div>

        <div className="vg-card p-4">
          <div className="flex items-center justify-between text-[11px] font-semibold text-slate-400">
            <span>{isZh ? "第一大重仓 & 集中度" : "Top Position Concentration"}</span>
            {metrics.topHolding && metrics.topHolding.weightPct >= 30 && (
              <AlertTriangle className="h-4 w-4 text-amber-400" />
            )}
          </div>
          {metrics.topHolding ? (
            <>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="font-mono text-xl font-black text-white">
                  {metrics.topHolding.ticker}
                </span>
                <span
                  className={`font-mono text-lg font-extrabold ${
                    metrics.topHolding.weightPct >= 30 ? "text-amber-400" : "text-cyan-400"
                  }`}
                >
                  {metrics.topHolding.weightPct.toFixed(1)}%
                </span>
              </div>
              <div className="mt-1.5 text-[11px] text-slate-400">
                {metrics.topHolding.weightPct >= 30
                  ? isZh
                    ? "单一标的占比 >30%，注意集中度风险"
                    : "Single holding >30% — watch concentration"
                  : isZh
                    ? "仓位分散度良好"
                    : "Well diversified top position"}
              </div>
            </>
          ) : (
            <div className="mt-2 text-xs text-slate-500">N/A</div>
          )}
        </div>
      </div>

      {/* Add / Edit Position Inline Panel */}
      {showForm && (
        <form onSubmit={handleSaveForm} className="vg-card space-y-3 border-cyan-500/40 p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-400">
              {isZh ? "录入 / 编辑持仓（支持摊薄负成本与基金）" : "Add / Edit Holding"}
            </h3>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="text-xs text-slate-400 hover:text-white"
            >
              {isZh ? "取消" : "Cancel"}
            </button>
          </div>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
            <label className="space-y-1 text-[11px]">
              <span className="text-slate-400">{isZh ? "代码 (如 QQQM / 0020.HK)" : "Ticker"}</span>
              <input
                required
                value={fTicker}
                onChange={(e) => setFTicker(e.target.value)}
                placeholder="QQQM"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
              />
            </label>
            <label className="space-y-1 text-[11px]">
              <span className="text-slate-400">{isZh ? "名称" : "Name"}</span>
              <input
                value={fName}
                onChange={(e) => setFName(e.target.value)}
                placeholder="NASDAQ 100 ETF"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
              />
            </label>
            <label className="space-y-1 text-[11px]">
              <span className="text-slate-400">{isZh ? "市场类别" : "Category"}</span>
              <select
                value={fCategory}
                onChange={(e) => {
                  const val = e.target.value as "US" | "HK" | "FUND";
                  setFCategory(val);
                  setFCurrency(val === "US" ? "USD" : "HKD");
                }}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
              >
                <option value="US">{isZh ? "美股 (USD)" : "US (USD)"}</option>
                <option value="HK">{isZh ? "港股 (HKD)" : "HK (HKD)"}</option>
                <option value="FUND">{isZh ? "基金 (HKD)" : "Fund (HKD)"}</option>
              </select>
            </label>
            <label className="space-y-1 text-[11px]">
              <span className="text-slate-400">{isZh ? "持有股数 / 份数" : "Shares"}</span>
              <input
                required
                type="number"
                step="any"
                value={fShares}
                onChange={(e) => setFShares(e.target.value)}
                placeholder="10"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
              />
            </label>
            <label className="space-y-1 text-[11px]">
              <span className="text-slate-400">{isZh ? `摊薄成本 (${fCurrency}，可为负)` : `Avg Cost (${fCurrency})`}</span>
              <input
                required
                type="number"
                step="any"
                value={fAvgCost}
                onChange={(e) => setFAvgCost(e.target.value)}
                placeholder="200.00"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
              />
            </label>
            <label className="space-y-1 text-[11px]">
              <span className="text-slate-400">{isZh ? "参考价（基金必填/兜底）" : "Fallback Price"}</span>
              <input
                type="number"
                step="any"
                value={fManualPrice}
                onChange={(e) => setFManualPrice(e.target.value)}
                placeholder="可选"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
              />
            </label>
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              className="rounded-lg bg-emerald-500 px-4 py-1.5 text-xs font-extrabold text-slate-950 hover:bg-emerald-400"
            >
              {isZh ? "保存持仓" : "Save Position"}
            </button>
          </div>
        </form>
      )}

      {/* Charts Row: Allocation Donut + P&L Contribution Bar Chart */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Left: Allocation Donut */}
        <div className="vg-card p-5">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-white">
                {isZh ? "资产配置与仓位权重" : "Asset Allocation & Weights"}
              </h3>
              <p className="text-[11px] text-slate-400">
                {isZh ? `统一折合 ${displayCurrency} 计算占比` : `Normalized in ${displayCurrency}`}
              </p>
            </div>
            <div className="inline-flex rounded-lg border border-slate-700 bg-slate-900 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setPieMode("holding")}
                className={`rounded-md px-2.5 py-1 font-bold transition ${
                  pieMode === "holding" ? "bg-cyan-500 text-slate-950" : "text-slate-400 hover:text-white"
                }`}
              >
                {isZh ? "按标的" : "By Holding"}
              </button>
              <button
                type="button"
                onClick={() => setPieMode("category")}
                className={`rounded-md px-2.5 py-1 font-bold transition ${
                  pieMode === "category" ? "bg-cyan-500 text-slate-950" : "text-slate-400 hover:text-white"
                }`}
              >
                {isZh ? "按市场" : "By Market"}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 items-center gap-4 sm:grid-cols-5">
            <div className="h-60 sm:col-span-3">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={activePieData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={56}
                    outerRadius={92}
                    paddingAngle={2}
                  >
                    {activePieData.map((_, idx) => (
                      <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} stroke="none" />
                    ))}
                  </Pie>
                  <Tooltip
                    formatter={(value: number, _name: string, item: { payload?: { weightPct?: number; fullName?: string } }) => [
                      `${fmtMoney(value, displayCurrency)} (${item?.payload?.weightPct ?? 0}%)`,
                      item?.payload?.fullName || "",
                    ]}
                    contentStyle={{
                      backgroundColor: "#0f172a",
                      borderColor: "#334155",
                      borderRadius: "0.75rem",
                      fontSize: "12px",
                      color: "#f8fafc",
                      boxShadow: "0 10px 25px rgba(0,0,0,0.45)",
                    }}
                    itemStyle={{ color: "#f8fafc", fontWeight: 600 }}
                    labelStyle={{ color: "#38bdf8", fontWeight: 700 }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              {activePieData.map((entry, idx) => (
                <div key={entry.name} className="flex items-center justify-between gap-2 text-xs">
                  <div className="flex min-w-0 items-center gap-2">
                    <span
                      className="h-2.5 w-2.5 shrink-0 rounded-full"
                      style={{ backgroundColor: CHART_COLORS[idx % CHART_COLORS.length] }}
                    />
                    <span className="truncate font-mono font-semibold text-slate-200">
                      {entry.name}
                    </span>
                  </div>
                  <span className="shrink-0 font-mono text-[11px] font-bold text-slate-400">
                    {entry.weightPct}%
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: P&L Contribution Bar Chart */}
        <div className="vg-card p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-white">
                {isZh ? `个股累计盈亏贡献排行 (${displayCurrency})` : `Cumulative P&L by Holding (${displayCurrency})`}
              </h3>
              <p className="text-[11px] text-slate-400">
                {isZh ? "绿柱为盈利贡献，红柱为当前浮亏（含已摊薄负成本利润）" : "Green = profit contribution, Red = unrealized loss"}
              </p>
            </div>
          </div>

          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={metrics.pnlBarData}
                margin={{ top: 8, right: 12, left: 4, bottom: 18 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.18)" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fill: "#94a3b8", fontSize: 10 }}
                  angle={-30}
                  textAnchor="end"
                  interval={0}
                  height={44}
                />
                <YAxis
                  tick={{ fill: "#94a3b8", fontSize: 10 }}
                  tickFormatter={(v: number) =>
                    Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(1)}k` : String(v)
                  }
                />
                <ReferenceLine y={0} stroke="#64748b" />
                <Tooltip
                  formatter={(value: number, _name: string, item: { payload?: { nativePnl?: string; fullName?: string } }) => [
                    `${fmtMoney(value, displayCurrency, true)} (${item?.payload?.nativePnl ?? ""})`,
                    item?.payload?.fullName || "",
                  ]}
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    borderRadius: "0.75rem",
                    fontSize: "12px",
                    color: "#f8fafc",
                    boxShadow: "0 10px 25px rgba(0,0,0,0.45)",
                  }}
                  itemStyle={{ color: "#f8fafc", fontWeight: 600 }}
                  labelStyle={{ color: "#38bdf8", fontWeight: 700, marginBottom: "2px" }}
                />
                <Bar dataKey="pnl" radius={[4, 4, 0, 0]}>
                  {metrics.pnlBarData.map((entry, idx) => (
                    <Cell key={idx} fill={entry.pnl >= 0 ? "#10b981" : "#f43f5e"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Diagnostic Insights Strip */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <div className="vg-card p-3.5 text-xs">
          <div className="font-bold text-cyan-400">
            {isZh ? "市场配比概览" : "Market Mix"}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-2 font-mono text-[11px] text-slate-300">
            <span>
              {isZh ? "美股" : "US"}{" "}
              <strong className="text-white">
                {metrics.totalAssets > 0
                  ? ((metrics.categoryTotals.US / metrics.totalAssets) * 100).toFixed(1)
                  : "0"}
                %
              </strong>
            </span>
            <span>·</span>
            <span>
              {isZh ? "港股" : "HK"}{" "}
              <strong className="text-white">
                {metrics.totalAssets > 0
                  ? ((metrics.categoryTotals.HK / metrics.totalAssets) * 100).toFixed(1)
                  : "0"}
                %
              </strong>
            </span>
            <span>·</span>
            <span>
              {isZh ? "基金" : "Fund"}{" "}
              <strong className="text-white">
                {metrics.totalAssets > 0
                  ? ((metrics.categoryTotals.FUND / metrics.totalAssets) * 100).toFixed(1)
                  : "0"}
                %
              </strong>
            </span>
          </div>
        </div>

        <div className="vg-card p-3.5 text-xs">
          <div className="font-bold text-emerald-400">
            {isZh ? "已回本「零成本」仓位" : "House-Money (Negative Cost) Positions"}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {metrics.houseMoneyRows.length > 0 ? (
              metrics.houseMoneyRows.map((r) => (
                <span
                  key={r.ticker}
                  className="rounded-md bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] font-bold text-emerald-300"
                >
                  {r.ticker} ({fmtMoney(r.pnlDisp, displayCurrency, true)})
                </span>
              ))
            ) : (
              <span className="text-slate-500">{isZh ? "暂无负成本持仓" : "None"}</span>
            )}
          </div>
        </div>

        <div className="vg-card p-3.5 text-xs">
          <div className="font-bold text-rose-400">
            {isZh ? "主要浮亏监控" : "Top Underwater Positions"}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {metrics.drawdownRows.length > 0 ? (
              metrics.drawdownRows.map((r) => (
                <span
                  key={r.ticker}
                  className="rounded-md bg-rose-500/15 px-2 py-0.5 font-mono text-[11px] font-bold text-rose-300"
                >
                  {r.ticker} ({fmtMoney(r.pnlDisp, displayCurrency, true)})
                </span>
              ))
            ) : (
              <span className="text-emerald-400">{isZh ? "全部持仓均处于盈利状态" : "All holdings green!"}</span>
            )}
          </div>
        </div>
      </div>

      {/* Full Interactive Holdings Table */}
      <div className="vg-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-5 py-3.5">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {(
              [
                ["ALL", isZh ? `全部 (${positions.length})` : `All (${positions.length})`],
                ["US", isZh ? `美股 (${metrics.categoryCounts.US})` : `US (${metrics.categoryCounts.US})`],
                ["HK", isZh ? `港股 (${metrics.categoryCounts.HK})` : `HK (${metrics.categoryCounts.HK})`],
                ["FUND", isZh ? `基金 (${metrics.categoryCounts.FUND})` : `Fund (${metrics.categoryCounts.FUND})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilterCat(key)}
                className={`rounded-lg px-3 py-1.5 font-bold transition ${
                  filterCat === key
                    ? "bg-cyan-500 text-slate-950"
                    : "bg-slate-900 text-slate-400 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
            <span>{isZh ? "排序:" : "Sort:"}</span>
            {(
              [
                ["value", isZh ? "市值" : "Value"],
                ["pnl", isZh ? "累计盈亏" : "Total P&L"],
                ["day", isZh ? "今日盈亏" : "Day P&L"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setSortBy(k)}
                className={`rounded-md px-2 py-1 font-semibold ${
                  sortBy === k ? "bg-slate-800 text-cyan-300" : "hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-900/70 text-[11px] uppercase tracking-wider text-slate-400">
                <th className="px-4 py-3">{isZh ? "标的 / 名称" : "Asset"}</th>
                <th className="px-3 py-3 text-right">{isZh ? "持仓数量" : "Shares"}</th>
                <th className="px-3 py-3 text-right">{isZh ? "现价 / 摊薄成本" : "Price / Cost"}</th>
                <th className="px-3 py-3 text-right">{isZh ? `实时市值 (${displayCurrency})` : `Value (${displayCurrency})`}</th>
                <th className="px-3 py-3">{isZh ? "仓位占比" : "Weight"}</th>
                <th className="px-3 py-3 text-right">{isZh ? "累计盈亏" : "Total P&L"}</th>
                <th className="px-3 py-3 text-right">{isZh ? "今日盈亏" : "Day P&L"}</th>
                <th className="px-4 py-3 text-right">{isZh ? "操作" : "Actions"}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredRows.map((row) => (
                <tr key={row.ticker} className="transition hover:bg-slate-900/40">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-white">
                        {row.cat === "FUND" ? "FUND" : row.ticker}
                      </span>
                      <span
                        className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                          row.cat === "US"
                            ? "bg-cyan-500/15 text-cyan-300"
                            : row.cat === "HK"
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-violet-500/15 text-violet-300"
                        }`}
                      >
                        {row.cat === "US" ? "美股" : row.cat === "HK" ? "港股" : "基金"}
                      </span>
                    </div>
                    <div className="mt-0.5 max-w-[200px] truncate text-[11px] text-slate-400">
                      {row.name}
                    </div>
                  </td>

                  <td className="px-3 py-3 text-right font-mono tabular-nums text-slate-200">
                    {row.shares.toLocaleString(undefined, { maximumFractionDigits: 4 })}
                  </td>

                  <td className="px-3 py-3 text-right font-mono tabular-nums">
                    <div className="font-semibold text-white">
                      {row.livePrice.toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 3,
                      })}{" "}
                      <span className="text-[10px] text-slate-400">{row.nativeCcy}</span>
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {row.isHouseMoney ? (
                        <span className="text-emerald-400">
                          {row.avgCost.toFixed(2)} ({isZh ? "已回本" : "House $"})
                        </span>
                      ) : (
                        row.avgCost.toFixed(3)
                      )}
                    </div>
                  </td>

                  <td className="px-3 py-3 text-right font-mono tabular-nums">
                    <div className="font-bold text-white">
                      {fmtMoney(row.mktValDisp, displayCurrency)}
                    </div>
                    {row.nativeCcy !== displayCurrency && (
                      <div className="text-[10px] text-slate-400">
                        {fmtMoney(row.mktValNative, row.nativeCcy)}
                      </div>
                    )}
                  </td>

                  <td className="px-3 py-3">
                    <div className="flex items-center gap-2">
                      <div className="h-2 w-16 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-cyan-500"
                          style={{ width: `${Math.min(100, row.weightPct * 2.2)}%` }}
                        />
                      </div>
                      <span className="font-mono text-[11px] font-semibold text-slate-300">
                        {row.weightPct.toFixed(1)}%
                      </span>
                    </div>
                  </td>

                  <td className="px-3 py-3 text-right font-mono tabular-nums">
                    <div
                      className={`font-bold ${
                        row.pnlDisp >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtMoney(row.pnlDisp, displayCurrency, true)}
                    </div>
                    <div className="text-[10px] text-slate-400">
                      {row.isHouseMoney
                        ? isZh
                          ? "纯利润奔跑"
                          : "Pure profit"
                        : row.pnlPct !== null
                          ? `${row.pnlPct >= 0 ? "+" : ""}${row.pnlPct.toFixed(2)}%`
                          : "-"}
                    </div>
                  </td>

                  <td className="px-3 py-3 text-right font-mono tabular-nums">
                    <div
                      className={`font-semibold ${
                        row.dayPnlDisp >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {fmtMoney(row.dayPnlDisp, displayCurrency, true)}
                    </div>
                    {row.dayPct !== null && (
                      <div
                        className={`text-[10px] ${
                          row.dayPct >= 0 ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {row.dayPct >= 0 ? "+" : ""}
                        {row.dayPct.toFixed(2)}%
                      </div>
                    )}
                  </td>

                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-1">
                      {row.cat !== "FUND" && (
                        <button
                          type="button"
                          onClick={() => onInspectTicker(row.ticker)}
                          className="inline-flex items-center gap-1 rounded-lg bg-cyan-500/15 px-2 py-1 text-[11px] font-bold text-cyan-300 hover:bg-cyan-500/25"
                          title={isZh ? "查看行情与 AI 深度分析" : "Inspect & AI Analyze"}
                        >
                          <Sparkles className="h-3 w-3" />
                          {isZh ? "分析" : "Analyze"}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => openEditForm(row)}
                        className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
                        title={isZh ? "编辑" : "Edit"}
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onRemovePosition(row.ticker)}
                        className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-rose-400"
                        title={isZh ? "删除" : "Delete"}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
