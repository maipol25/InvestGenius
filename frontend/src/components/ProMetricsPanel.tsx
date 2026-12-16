import React from "react";
import { BarChart3, Building2, Layers, Shield, Target } from "lucide-react";
import {
  AnalysisReport,
  EquityFundamentals,
  EtfFundamentals,
  Language,
} from "../types/report";
import { t } from "../i18n/translations";

interface Props {
  report: AnalysisReport;
  lang: Language;
}

function fmtMoney(val: number | null, currency: string): string {
  if (val === null || val === undefined) return "N/A";
  const sign = val < 0 ? "-" : "";
  const av = Math.abs(val);
  if (av >= 1e12) return `${sign}${currency} ${(av / 1e12).toFixed(2)}T`;
  if (av >= 1e9) return `${sign}${currency} ${(av / 1e9).toFixed(2)}B`;
  if (av >= 1e6) return `${sign}${currency} ${(av / 1e6).toFixed(1)}M`;
  return `${sign}${currency} ${av.toLocaleString()}`;
}

function fmtNum(val: number | null, suffix = "", signed = false): string {
  if (val === null || val === undefined) return "N/A";
  const sign = signed && val > 0 ? "+" : "";
  return `${sign}${val.toFixed(2)}${suffix}`;
}

const MetricRow: React.FC<{ label: string; value: string; accent?: string }> = ({
  label,
  value,
  accent = "text-slate-100",
}) => (
  <div className="flex items-center justify-between border-b border-slate-800/70 py-1.5 text-xs last:border-b-0">
    <span className="text-slate-400">{label}</span>
    <span className={`font-mono font-semibold tabular-nums ${accent}`}>{value}</span>
  </div>
);

export const ProMetricsPanel: React.FC<Props> = ({ report, lang }) => {
  const isZh = lang === "zh";

  if (report.asset_type === "ETF") {
    const f = report.fundamentals as EtfFundamentals;
    return (
      <section className="vg-card p-5 space-y-5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-bold tracking-wide text-slate-100 uppercase">
              {t(lang, "proMetricsTitle")} · ETF
            </h2>
          </div>
          <span className="rounded-md bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-cyan-300 ring-1 ring-cyan-500/30">
            PRO TERMINAL
          </span>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="mb-2 text-xs font-bold text-cyan-400">
              {isZh ? "核心效率与风险指标" : "Efficiency & Risk Metrics"}
            </div>
            <MetricRow
              label={isZh ? "年化费率 (Expense Ratio)" : "Expense Ratio"}
              value={fmtNum(f.expense_ratio_pct, "%")}
              accent="text-emerald-400"
            />
            <MetricRow
              label={isZh ? "股息率 (Dividend Yield)" : "Dividend Yield"}
              value={fmtNum(f.dividend_yield_pct, "%")}
            />
            <MetricRow
              label={isZh ? "近 3 年年化收益 (CAGR)" : "3Y Annualized Return (CAGR)"}
              value={fmtNum(f.cagr_3y_pct, "%", true)}
              accent={f.cagr_3y_pct !== null && f.cagr_3y_pct >= 0 ? "text-emerald-400" : "text-rose-400"}
            />
            <MetricRow
              label={isZh ? "近 3 年最大回撤" : "3Y Max Drawdown"}
              value={f.max_drawdown_3y_pct !== null ? `-${f.max_drawdown_3y_pct.toFixed(2)}%` : "N/A"}
              accent="text-rose-400"
            />
            <MetricRow
              label={isZh ? "距 3 年高点回撤" : "Drawdown from 3Y High"}
              value={f.drawdown_from_3y_high_pct !== null ? `-${f.drawdown_from_3y_high_pct.toFixed(2)}%` : "N/A"}
              accent="text-amber-400"
            />
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="mb-2 text-xs font-bold text-cyan-400">
              {isZh ? "价格位置与均线偏离" : "3Y Range & Moving Average"}
            </div>
            <MetricRow label={isZh ? "3年最高价" : "3Y High"} value={fmtNum(f.high_3y, ` ${f.currency}`)} />
            <MetricRow label={isZh ? "3年最低价" : "3Y Low"} value={fmtNum(f.low_3y, ` ${f.currency}`)} />
            <MetricRow
              label={isZh ? "3年价格分位" : "3Y Price Percentile"}
              value={fmtNum(f.price_position_3y_pct, "%")}
              accent="text-cyan-300"
            />
            <MetricRow label={isZh ? "200日均线" : "200-Day MA"} value={fmtNum(f.ma_200d, ` ${f.currency}`)} />
            <MetricRow
              label={isZh ? "偏离 200日均线" : "Distance vs 200D MA"}
              value={fmtNum(f.distance_from_200d_ma_pct, "%", true)}
              accent={
                f.distance_from_200d_ma_pct !== null && f.distance_from_200d_ma_pct >= 0
                  ? "text-emerald-400"
                  : "text-rose-400"
              }
            />
          </div>
        </div>

        {/* Top 10 Holdings Bar Chart */}
        {f.top_holdings && f.top_holdings.length > 0 && (
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-xs font-bold text-slate-200">{t(lang, "proEtfHoldingsTitle")}</span>
              {f.top_10_weight_pct !== null && (
                <span className="font-mono text-xs font-semibold text-cyan-400">
                  Top 10: {f.top_10_weight_pct.toFixed(2)}%
                </span>
              )}
            </div>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {f.top_holdings.map((h) => {
                const w = h.weight_pct ?? 0;
                return (
                  <div key={h.symbol} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="truncate pr-2 text-slate-300">
                        <span className="font-mono font-bold text-cyan-300">{h.symbol}</span>{" "}
                        <span className="text-slate-400">{h.name}</span>
                      </span>
                      <span className="font-mono font-semibold text-slate-200">
                        {h.weight_pct !== null ? `${h.weight_pct.toFixed(2)}%` : "N/A"}
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-emerald-400"
                        style={{ width: `${Math.min(100, w * 8)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>
    );
  }

  // EQUITY Pro Matrix
  const f = report.fundamentals as EquityFundamentals;
  const pos = Math.max(0, Math.min(100, f.price_position_3y_pct ?? 0));

  return (
    <section className="vg-card p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-bold tracking-wide text-slate-100 uppercase">
            {t(lang, "proMetricsTitle")} · EQUITY
          </h2>
        </div>
        <span className="rounded-md bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-cyan-300 ring-1 ring-cyan-500/30">
          PRO TERMINAL
        </span>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {/* 1. Valuation */}
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-cyan-400">
            <Building2 className="h-3.5 w-3.5" />
            {t(lang, "proValuationGroup")}
          </div>
          <MetricRow label={isZh ? "总市值" : "Market Cap"} value={fmtMoney(f.market_cap, f.currency)} />
          <MetricRow
            label={isZh ? "静态市盈率 (TTM PE)" : "Trailing P/E"}
            value={f.trailing_pe !== null ? `${f.trailing_pe.toFixed(2)}x` : f.trailing_pe_status}
            accent={f.trailing_pe_status !== "NORMAL" ? "text-amber-400" : "text-slate-100"}
          />
          <MetricRow
            label={isZh ? "远期市盈率 (Fwd PE)" : "Forward P/E"}
            value={f.forward_pe !== null ? `${f.forward_pe.toFixed(2)}x` : "N/A"}
            accent="text-cyan-300"
          />
          <MetricRow
            label={isZh ? "市销率 (P/S)" : "Price / Sales"}
            value={f.price_to_sales !== null ? `${f.price_to_sales.toFixed(2)}x` : "N/A"}
          />
          <MetricRow
            label={isZh ? "股息率" : "Dividend Yield"}
            value={fmtNum(f.dividend_yield_pct, "%")}
          />
        </div>

        {/* 2. Profitability & Cash */}
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-emerald-400">
            <BarChart3 className="h-3.5 w-3.5" />
            {t(lang, "proProfitGroup")}
          </div>
          <MetricRow
            label="ROE"
            value={fmtNum(f.roe_pct, "%")}
            accent={f.roe_pct !== null && f.roe_pct >= 15 ? "text-emerald-400" : "text-slate-100"}
          />
          <MetricRow
            label={isZh ? "自由现金流 (FCF)" : "Free Cash Flow"}
            value={fmtMoney(f.free_cash_flow, f.currency)}
            accent={f.free_cash_flow !== null && f.free_cash_flow > 0 ? "text-emerald-400" : "text-rose-400"}
          />
          <MetricRow
            label={isZh ? "FCF 收益率" : "FCF Yield"}
            value={fmtNum(f.fcf_yield_pct, "%")}
          />
          <MetricRow
            label={isZh ? "营收同比增速" : "Revenue YoY"}
            value={fmtNum(f.revenue_growth_yoy_pct, "%", true)}
            accent={f.revenue_growth_yoy_pct !== null && f.revenue_growth_yoy_pct >= 0 ? "text-emerald-400" : "text-rose-400"}
          />
          <MetricRow
            label={isZh ? "净利润同比" : "Net Income YoY"}
            value={fmtNum(f.net_income_growth_yoy_pct, "%", true)}
            accent={f.net_income_growth_yoy_pct !== null && f.net_income_growth_yoy_pct >= 0 ? "text-emerald-400" : "text-rose-400"}
          />
        </div>

        {/* 3. Balance Sheet */}
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-amber-400">
            <Shield className="h-3.5 w-3.5" />
            {t(lang, "proBalanceGroup")}
          </div>
          <MetricRow label={isZh ? "总现金储备" : "Total Cash"} value={fmtMoney(f.total_cash, f.currency)} />
          <MetricRow label={isZh ? "总负债" : "Total Debt"} value={fmtMoney(f.total_debt, f.currency)} />
          <MetricRow
            label={isZh ? "现金/负债比" : "Cash / Debt"}
            value={f.cash_to_debt !== null ? `${f.cash_to_debt.toFixed(2)}x` : "N/A"}
            accent={f.cash_to_debt !== null && f.cash_to_debt >= 1 ? "text-emerald-400" : "text-amber-300"}
          />
          <MetricRow
            label={isZh ? "负债权益比 (D/E)" : "Debt / Equity"}
            value={fmtNum(f.debt_to_equity)}
          />
          <MetricRow
            label={isZh ? "财报币种对齐" : "FX Alignment"}
            value={
              f.currency_audit.normalized
                ? `${f.currency_audit.reporting_currency}->${f.currency_audit.trading_currency}`
                : f.currency_audit.trading_currency
            }
            accent={f.currency_audit.normalized ? "text-cyan-300" : "text-slate-300"}
          />
        </div>

        {/* 4. Technical & Analyst Consensus */}
        <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-indigo-400">
            <Target className="h-3.5 w-3.5" />
            {t(lang, "proTechGroup")}
          </div>
          <MetricRow
            label={isZh ? "分析师目标均价" : "Analyst Target"}
            value={fmtNum(f.analyst_target_mean, ` ${f.currency}`)}
          />
          <MetricRow
            label={isZh ? "目标价潜在空间" : "Target Upside"}
            value={fmtNum(f.analyst_upside_pct, "%", true)}
            accent={f.analyst_upside_pct !== null && f.analyst_upside_pct >= 0 ? "text-emerald-400" : "text-rose-400"}
          />
          <MetricRow label={isZh ? "200日均线" : "200-Day MA"} value={fmtNum(f.ma_200d, ` ${f.currency}`)} />
          <MetricRow
            label={isZh ? "偏离 200日均线" : "vs 200D MA"}
            value={fmtNum(f.distance_from_200d_ma_pct, "%", true)}
          />
          <div className="pt-2">
            <div className="flex justify-between font-mono text-[10px] text-slate-400">
              <span>L: {f.low_3y ?? "-"}</span>
              <span className="text-cyan-300">{f.price_position_3y_pct ?? "-"}%</span>
              <span>H: {f.high_3y ?? "-"}</span>
            </div>
            <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-emerald-400 via-amber-400 to-rose-500"
                style={{ width: `${pos}%` }}
              />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};
