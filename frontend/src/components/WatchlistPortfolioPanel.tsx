import React, { useEffect, useState } from "react";
import {
  ArrowLeftRight,
  Briefcase,
  Plus,
  RefreshCw,
  Search,
  Star,
  Trash2,
  Wallet,
} from "lucide-react";
import {
  Language,
  PortfolioPosition,
  QuoteItem,
  SearchResultItem,
  WatchlistEntry,
} from "../types/report";
import { t } from "../i18n/translations";
import { searchTickers } from "../lib/api";

interface Props {
  lang: Language;
  activeTicker?: string;
  activePrice?: number | null;
  activeCurrency?: string;
  watchlist: WatchlistEntry[];
  onAddWatchlist: (entry: WatchlistEntry) => void;
  onRemoveWatchlist: (ticker: string) => void;
  onSelectTicker: (ticker: string) => void;
  quotes: Record<string, QuoteItem>;
  isRefreshingQuotes: boolean;
  onRefreshQuotes: () => void;
  usdHkdRate: number;
  displayCurrency: "HKD" | "USD";
  onDisplayCurrencyChange: (ccy: "HKD" | "USD") => void;
  cashBalance: number;
  onCashBalanceChange: (val: number) => void;
  positions: PortfolioPosition[];
  onUpsertPosition: (pos: PortfolioPosition) => void;
  onRemovePosition: (ticker: string) => void;
}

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

export const WatchlistPortfolioPanel: React.FC<Props> = ({
  lang,
  activeTicker,
  activePrice,
  activeCurrency = "USD",
  watchlist,
  onAddWatchlist,
  onRemoveWatchlist,
  onSelectTicker,
  quotes,
  isRefreshingQuotes,
  onRefreshQuotes,
  usdHkdRate,
  displayCurrency,
  onDisplayCurrencyChange,
  cashBalance,
  onCashBalanceChange,
  positions,
  onUpsertPosition,
  onRemovePosition,
}) => {
  const [tab, setTab] = useState<"watchlist" | "portfolio">("watchlist");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResultItem[]>([]);
  const [isSearching, setIsSearching] = useState(false);

  const [showForm, setShowForm] = useState(false);
  const [formTicker, setFormTicker] = useState("");
  const [formCurrency, setFormCurrency] = useState<"USD" | "HKD">("USD");
  const [formCost, setFormCost] = useState("");
  const [formShares, setFormShares] = useState("");
  const [formInvestAmt, setFormInvestAmt] = useState("");

  useEffect(() => {
    const q = searchQuery.trim();
    if (!q) {
      setSearchResults([]);
      return;
    }
    const timer = setTimeout(() => {
      setIsSearching(true);
      searchTickers(q)
        .then(setSearchResults)
        .finally(() => setIsSearching(false));
    }, 300);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  // Compute live portfolio totals converted to displayCurrency (HKD or USD)
  let totalMarketValue = 0;
  let totalCostBasis = 0;
  let totalDayPnl = 0;

  const enrichedPositions = positions.map((pos) => {
    const isFund = pos.category === "FUND" || pos.ticker.startsWith("FUND:");
    const q = isFund ? undefined : quotes[pos.ticker];
    const posCcy = (q?.currency || pos.currency || (pos.ticker.endsWith(".HK") ? "HKD" : "USD")).toUpperCase();
    const livePrice = q?.price ?? pos.manualPrice ?? Math.max(0, pos.avgCost);
    const mktValNative = livePrice * pos.shares;
    const costValNative = pos.avgCost * pos.shares;
    const pnlNative = mktValNative - costValNative;
    const pnlPct = costValNative > 0 ? (pnlNative / costValNative) * 100 : 0;
    const dayPnlNative = isFund ? (pos.manualDayPnl ?? 0) : (q?.change ?? 0) * pos.shares;

    const mktValDisp = toDisplayCurrency(mktValNative, posCcy, displayCurrency, usdHkdRate);
    const costValDisp = toDisplayCurrency(costValNative, posCcy, displayCurrency, usdHkdRate);
    const dayPnlDisp = toDisplayCurrency(dayPnlNative, posCcy, displayCurrency, usdHkdRate);

    totalMarketValue += mktValDisp;
    totalCostBasis += costValDisp;
    totalDayPnl += dayPnlDisp;

    return {
      ...pos,
      posCcy,
      livePrice,
      mktValNative,
      mktValDisp,
      pnlNative,
      pnlPct,
    };
  });

  // cashBalance is stored in displayCurrency when edited directly
  const totalEquity = cashBalance + totalMarketValue;
  const otherCcy: "HKD" | "USD" = displayCurrency === "HKD" ? "USD" : "HKD";
  const totalEquityOther = toDisplayCurrency(totalEquity, displayCurrency, otherCcy, usdHkdRate);
  const totalPnl = totalMarketValue - totalCostBasis;
  const totalPnlPct = totalCostBasis > 0 ? (totalPnl / totalCostBasis) * 100 : 0;
  const ccySymbol = displayCurrency === "HKD" ? "HK$" : "US$";
  const otherSymbol = otherCcy === "HKD" ? "HK$" : "US$";

  const openQuickAddForActive = () => {
    const sym = activeTicker || "";
    setFormTicker(sym);
    const ccy: "USD" | "HKD" =
      activeCurrency.toUpperCase() === "HKD" || sym.endsWith(".HK") ? "HKD" : "USD";
    setFormCurrency(ccy);
    const p = activePrice ?? quotes[sym]?.price ?? "";
    setFormCost(p ? String(p) : "");
    setFormShares("");
    setFormInvestAmt("");
    setShowForm(true);
  };

  const handleSavePosition = (e: React.FormEvent) => {
    e.preventDefault();
    const sym = formTicker.trim().toUpperCase();
    const cost = parseFloat(formCost);
    let shares = parseFloat(formShares);
    const investAmt = parseFloat(formInvestAmt);

    if (!sym || !Number.isFinite(cost) || cost <= 0) return;
    if ((!Number.isFinite(shares) || shares <= 0) && Number.isFinite(investAmt) && investAmt > 0) {
      shares = Number((investAmt / cost).toFixed(4));
    }
    if (!Number.isFinite(shares) || shares <= 0) return;

    onUpsertPosition({
      ticker: sym,
      name: quotes[sym]?.name || sym,
      shares,
      avgCost: cost,
      currency: formCurrency,
    });
    setShowForm(false);
    setFormShares("");
    setFormInvestAmt("");
  };

  return (
    <aside className="vg-card flex flex-col overflow-hidden lg:sticky lg:top-[124px] lg:max-h-[calc(100vh-144px)]">
      {/* Tabs */}
      <div className="flex items-center border-b border-slate-800 bg-slate-950/60">
        <button
          type="button"
          onClick={() => setTab("watchlist")}
          className={`flex flex-1 items-center justify-center gap-1.5 py-3 text-xs font-bold transition ${
            tab === "watchlist"
              ? "border-b-2 border-cyan-400 text-cyan-300 bg-slate-900/60"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <Star className="h-3.5 w-3.5" />
          {t(lang, "tabWatchlist")} ({watchlist.length})
        </button>
        <button
          type="button"
          onClick={() => setTab("portfolio")}
          className={`flex flex-1 items-center justify-center gap-1.5 py-3 text-xs font-bold transition ${
            tab === "portfolio"
              ? "border-b-2 border-cyan-400 text-cyan-300 bg-slate-900/60"
              : "text-slate-400 hover:text-slate-200"
          }`}
        >
          <Briefcase className="h-3.5 w-3.5" />
          {t(lang, "tabPortfolio")} ({positions.length})
        </button>
        <button
          type="button"
          onClick={onRefreshQuotes}
          title={t(lang, "refreshQuotes")}
          className="px-3 py-3 text-slate-400 hover:text-cyan-300"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${isRefreshingQuotes ? "animate-spin text-cyan-400" : ""}`}
          />
        </button>
      </div>

      {/* TAB 1: WATCHLIST */}
      {tab === "watchlist" && (
        <div className="flex flex-1 flex-col overflow-hidden p-3 space-y-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t(lang, "searchAddPlaceholder")}
              className="w-full rounded-xl border border-slate-700 bg-slate-950/90 py-2 pl-8 pr-3 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-500 focus:outline-none"
            />
            {searchQuery.trim() && (
              <div className="absolute left-0 right-0 top-10 z-30 max-h-60 overflow-y-auto rounded-xl border border-slate-700 bg-slate-950 shadow-2xl">
                {isSearching ? (
                  <div className="p-3 text-center text-xs text-slate-400">Searching...</div>
                ) : searchResults.length === 0 ? (
                  <div className="p-3 text-center text-xs text-slate-500">No matches</div>
                ) : (
                  searchResults.map((item) => {
                    const exists = watchlist.some((w) => w.ticker === item.symbol);
                    return (
                      <div
                        key={item.symbol}
                        className="flex items-center justify-between gap-2 border-b border-slate-800/80 px-3 py-2 text-xs last:border-b-0 hover:bg-slate-900"
                      >
                        <button
                          type="button"
                          onClick={() => {
                            onSelectTicker(item.symbol);
                            setSearchQuery("");
                          }}
                          className="min-w-0 flex-1 text-left"
                        >
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono font-bold text-white">{item.symbol}</span>
                            <span className="rounded bg-slate-800 px-1 py-0.5 font-mono text-[9px] text-slate-400">
                              {item.asset_type}
                            </span>
                          </div>
                          <div className="truncate text-[11px] text-slate-400">{item.name}</div>
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            onAddWatchlist({
                              ticker: item.symbol,
                              name: item.name,
                              asset_type: item.asset_type,
                            });
                            setSearchQuery("");
                          }}
                          className={`shrink-0 rounded-lg px-2 py-1 text-[11px] font-semibold ${
                            exists
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-cyan-500/15 text-cyan-300 hover:bg-cyan-500/25"
                          }`}
                        >
                          {exists ? "★" : "+"}
                        </button>
                      </div>
                    );
                  })
                )}
              </div>
            )}
          </div>

          <div className="flex-1 space-y-1.5 overflow-y-auto pr-0.5">
            {watchlist.map((item) => {
              const q = quotes[item.ticker];
              const isSelected = activeTicker === item.ticker;
              const pct = q?.change_pct ?? null;
              return (
                <div
                  key={item.ticker}
                  className={`group flex items-center justify-between rounded-xl border px-3 py-2.5 transition ${
                    isSelected
                      ? "border-cyan-500/50 bg-cyan-950/30"
                      : "border-slate-800/80 bg-slate-950/40 hover:border-slate-700 hover:bg-slate-900/70"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectTicker(item.ticker)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-xs font-bold text-white">{item.ticker}</span>
                      <span className="rounded bg-slate-800/90 px-1 py-0.5 font-mono text-[9px] text-slate-400">
                        {item.asset_type}
                      </span>
                    </div>
                    <div className="truncate text-[11px] text-slate-400">{item.name}</div>
                  </button>

                  <div className="flex items-center gap-2">
                    <div className="text-right font-mono tabular-nums">
                      <div className="text-xs font-bold text-slate-100">
                        {q?.price !== undefined && q?.price !== null ? q.price.toFixed(2) : "--"}
                      </div>
                      <div
                        className={`text-[10px] font-semibold ${
                          pct === null
                            ? "text-slate-500"
                            : pct >= 0
                            ? "text-emerald-400"
                            : "text-rose-400"
                        }`}
                      >
                        {pct !== null ? `${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%` : "--"}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => onRemoveWatchlist(item.ticker)}
                      className="rounded p-1 text-slate-600 opacity-0 transition hover:bg-slate-800 hover:text-rose-400 group-hover:opacity-100"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* TAB 2: PORTFOLIO (HKD / USD DUAL CURRENCY FOR HK INVESTORS) */}
      {tab === "portfolio" && (
        <div className="flex flex-1 flex-col overflow-hidden p-3 space-y-3">
          <div className="rounded-xl border border-slate-800 bg-slate-950/75 p-3.5 space-y-2.5">
            {/* Header + HKD/USD Toggle */}
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-400">
                <Wallet className="h-3.5 w-3.5 text-cyan-400" />
                {t(lang, "totalAssets")}
              </span>
              <button
                type="button"
                onClick={() =>
                  onDisplayCurrencyChange(displayCurrency === "HKD" ? "USD" : "HKD")
                }
                className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 font-mono text-[11px] font-bold text-cyan-300 transition hover:bg-cyan-500/25"
              >
                <ArrowLeftRight className="h-3 w-3" />
                {displayCurrency === "HKD" ? "HKD 港币" : "USD 美元"}
              </button>
            </div>

            {/* Dual Currency Total Equity Display */}
            <div>
              <div className="font-mono text-2xl font-black tabular-nums text-white">
                {ccySymbol}
                {totalEquity.toLocaleString(undefined, {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                })}
              </div>
              <div className="mt-0.5 flex items-center justify-between font-mono text-[11px] text-slate-400">
                <span>
                  ≈ {otherSymbol}
                  {totalEquityOther.toLocaleString(undefined, {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                  })}
                </span>
                <span className="text-[10px] text-slate-500">1 USD = {usdHkdRate.toFixed(2)} HKD</span>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 border-t border-slate-800/80 pt-2 text-[11px]">
              <div>
                <div className="text-slate-500">{t(lang, "totalPnl")}</div>
                <div
                  className={`font-mono font-bold tabular-nums ${
                    totalPnl >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {totalPnl >= 0 ? "+" : ""}
                  {ccySymbol}
                  {totalPnl.toFixed(2)} ({totalPnlPct >= 0 ? "+" : ""}
                  {totalPnlPct.toFixed(2)}%)
                </div>
              </div>
              <div>
                <div className="text-slate-500">{t(lang, "dayPnl")}</div>
                <div
                  className={`font-mono font-bold tabular-nums ${
                    totalDayPnl >= 0 ? "text-emerald-400" : "text-rose-400"
                  }`}
                >
                  {totalDayPnl >= 0 ? "+" : ""}
                  {ccySymbol}
                  {totalDayPnl.toFixed(2)}
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-slate-800/80 pt-2 text-[11px]">
              <span className="text-slate-400">
                {t(lang, "cashBalance")} ({displayCurrency})
              </span>
              <input
                type="number"
                min={0}
                step={100}
                value={cashBalance}
                onChange={(e) => onCashBalanceChange(Math.max(0, Number(e.target.value) || 0))}
                className="w-28 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-right font-mono text-xs font-semibold text-cyan-300 focus:border-cyan-500 focus:outline-none"
              />
            </div>
          </div>

          <button
            type="button"
            onClick={() => (showForm ? setShowForm(false) : openQuickAddForActive())}
            className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-cyan-500/15 py-2 text-xs font-bold text-cyan-300 ring-1 ring-cyan-500/30 transition hover:bg-cyan-500/25"
          >
            <Plus className="h-3.5 w-3.5" />
            {t(lang, "addPosition")}
          </button>

          {showForm && (
            <form
              onSubmit={handleSavePosition}
              className="space-y-2 rounded-xl border border-cyan-500/30 bg-slate-950/90 p-3 text-xs"
            >
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="text"
                  required
                  placeholder="NVDA / 0700.HK"
                  value={formTicker}
                  onChange={(e) => {
                    const v = e.target.value.toUpperCase();
                    setFormTicker(v);
                    if (v.endsWith(".HK")) setFormCurrency("HKD");
                  }}
                  className="col-span-2 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                />
                <select
                  value={formCurrency}
                  onChange={(e) => setFormCurrency(e.target.value as "USD" | "HKD")}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-2 py-1.5 font-mono text-xs text-cyan-300"
                >
                  <option value="USD">USD</option>
                  <option value="HKD">HKD</option>
                </select>
              </div>
              <input
                type="number"
                required
                step="any"
                min="0.0001"
                placeholder={`${t(lang, "avgCostLabel")} (${formCurrency})`}
                value={formCost}
                onChange={(e) => setFormCost(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="number"
                  step="any"
                  min="0"
                  placeholder={t(lang, "sharesLabel")}
                  value={formShares}
                  onChange={(e) => {
                    setFormShares(e.target.value);
                    if (e.target.value) setFormInvestAmt("");
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                />
                <input
                  type="number"
                  step="any"
                  min="0"
                  placeholder={t(lang, "investAmountLabel")}
                  value={formInvestAmt}
                  onChange={(e) => {
                    setFormInvestAmt(e.target.value);
                    if (e.target.value) setFormShares("");
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                />
              </div>
              <button
                type="submit"
                className="w-full rounded-lg bg-cyan-500 py-1.5 text-xs font-bold text-slate-950 hover:bg-cyan-400"
              >
                {t(lang, "savePosition")}
              </button>
            </form>
          )}

          {/* Positions List */}
          <div className="flex-1 space-y-2 overflow-y-auto pr-0.5">
            {enrichedPositions.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-[11px] leading-relaxed text-slate-500">
                {t(lang, "noPositions")}
              </div>
            ) : (
              enrichedPositions.map((p) => {
                const weight = totalEquity > 0 ? (p.mktValDisp / totalEquity) * 100 : 0;
                const nativeSym = p.posCcy === "HKD" ? "HK$" : "US$";
                return (
                  <div
                    key={p.ticker}
                    className="rounded-xl border border-slate-800/90 bg-slate-950/50 p-3 text-xs hover:border-slate-700"
                  >
                    <div className="flex items-center justify-between">
                      <button
                        type="button"
                        onClick={() => onSelectTicker(p.ticker)}
                        className="flex items-center gap-1.5 font-mono font-bold text-white hover:text-cyan-300"
                      >
                        <span>{p.ticker}</span>
                        <span className="rounded bg-slate-800 px-1 py-0.5 text-[9px] text-slate-400">
                          {p.posCcy}
                        </span>
                      </button>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] font-semibold text-slate-200">
                          {ccySymbol}
                          {p.mktValDisp.toFixed(2)}
                        </span>
                        <button
                          type="button"
                          onClick={() => onRemovePosition(p.ticker)}
                          className="text-slate-600 hover:text-rose-400"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </div>

                    <div className="mt-1.5 flex items-center justify-between font-mono text-[11px] text-slate-400">
                      <span>
                        {p.shares} @ {p.avgCost.toFixed(2)} → {p.livePrice.toFixed(2)}
                      </span>
                      <span
                        className={
                          p.pnlNative >= 0
                            ? "font-bold text-emerald-400"
                            : "font-bold text-rose-400"
                        }
                      >
                        {p.pnlNative >= 0 ? "+" : ""}
                        {nativeSym}
                        {p.pnlNative.toFixed(2)} ({p.pnlPct >= 0 ? "+" : ""}
                        {p.pnlPct.toFixed(1)}%)
                      </span>
                    </div>

                    <div className="mt-2 flex items-center gap-2">
                      <div className="h-1 flex-1 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-cyan-400"
                          style={{ width: `${Math.min(100, weight)}%` }}
                        />
                      </div>
                      <span className="font-mono text-[10px] text-slate-500">
                        {weight.toFixed(1)}%
                      </span>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </aside>
  );
};
