import React, { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AnalysisReport, Language } from "../types/report";
import { t } from "../i18n/translations";
import { fetchFilteredHistory, FilteredHistoryResponse } from "../lib/api";

interface Props {
  report: AnalysisReport;
  lang: Language;
}

type RangeKey = "1m" | "6m" | "1y" | "3y" | "5y" | "10y" | "max";
type GranularityKey = "day" | "week" | "month" | "year";

const RANGES: Array<{ key: RangeKey; zh: string; en: string }> = [
  { key: "1m", zh: "近1月", en: "1M" },
  { key: "6m", zh: "近6月", en: "6M" },
  { key: "1y", zh: "近1年", en: "1Y" },
  { key: "3y", zh: "近3年", en: "3Y" },
  { key: "5y", zh: "近5年", en: "5Y" },
  { key: "10y", zh: "近10年", en: "10Y" },
  { key: "max", zh: "上市以来", en: "ALL" },
];

const GRANULARITIES: Array<{ key: GranularityKey; zh: string; en: string }> = [
  { key: "day", zh: "日", en: "D" },
  { key: "week", zh: "周", en: "W" },
  { key: "month", zh: "月", en: "M" },
  { key: "year", zh: "年", en: "Y" },
];

export const PriceRangeChart: React.FC<Props> = ({ report, lang }) => {
  const { price_history: defaultHistory, fundamentals, currency, ticker } = report;
  const [range, setRange] = useState<RangeKey>("3y");
  const [granularity, setGranularity] = useState<GranularityKey>("week");
  const [customData, setCustomData] = useState<FilteredHistoryResponse | null>(null);
  const [loading, setLoading] = useState(false);

  // Reset to default 3Y weekly when switching ticker
  useEffect(() => {
    setRange("3y");
    setGranularity("week");
    setCustomData(null);
  }, [ticker]);

  // Fetch custom history whenever range or granularity differs from default 3Y weekly
  useEffect(() => {
    if (range === "3y" && granularity === "week") {
      setCustomData(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    fetchFilteredHistory(ticker, range, granularity)
      .then((res) => {
        if (!cancelled) setCustomData(res);
      })
      .catch(() => {
        if (!cancelled) setCustomData(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [ticker, range, granularity]);

  const points = customData ? customData.points : defaultHistory;
  if (!points || points.length === 0) return null;

  const isDefault = !customData;
  const highVal = isDefault ? fundamentals.high_3y : customData.high;
  const lowVal = isDefault ? fundamentals.low_3y : customData.low;
  const ma200 = fundamentals.ma_200d;
  const changePct = customData?.change_pct ?? (
    points.length >= 2 && points[0].close > 0
      ? Number((((points[points.length - 1].close - points[0].close) / points[0].close) * 100).toFixed(2))
      : null
  );

  const isZh = lang === "zh";
  const activeRangeLabel = RANGES.find((r) => r.key === range)?.[isZh ? "zh" : "en"] ?? "3Y";

  return (
    <section className="vg-card p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-bold uppercase tracking-wider text-slate-200">
              {isZh ? `${activeRangeLabel} 价格走势与均线` : `${activeRangeLabel} Price History & MA`}
            </h2>
            {changePct !== null && (
              <span
                className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-bold ${
                  changePct >= 0
                    ? "bg-emerald-500/15 text-emerald-500"
                    : "bg-rose-500/15 text-rose-500"
                }`}
              >
                {changePct >= 0 ? "+" : ""}
                {changePct.toFixed(2)}%
              </span>
            )}
            {loading && <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-500" />}
          </div>
          <p className="text-xs text-slate-400">
            {isZh
              ? `共 ${points.length} 个数据点 · 前复权（已处理拆股）· 支持近1月至上市以来及日/周/月/年`
              : `${points.length} pts · Split-adjusted · Filter 1M to IPO (ALL) by D / W / M / Y`}
          </p>
        </div>

        {/* Range & Granularity Filters */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl border border-slate-700/80 bg-slate-900/80 p-0.5">
            {RANGES.map((r) => (
              <button
                key={r.key}
                type="button"
                onClick={() => {
                  setRange(r.key);
                  if (r.key === "1m" && (granularity === "month" || granularity === "year")) {
                    setGranularity("day");
                  } else if (r.key === "max" && granularity === "day") {
                    setGranularity("month");
                  }
                }}
                className={`rounded-lg px-2 py-1 text-[11px] font-bold transition ${
                  range === r.key
                    ? "bg-cyan-500 text-slate-950"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                {isZh ? r.zh : r.en}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded-xl border border-slate-700/80 bg-slate-900/80 p-0.5">
            {GRANULARITIES.map((g) => (
              <button
                key={g.key}
                type="button"
                onClick={() => setGranularity(g.key)}
                className={`rounded-lg px-2 py-1 text-[11px] font-bold transition ${
                  granularity === g.key
                    ? "bg-emerald-500 text-slate-950"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                {isZh ? g.zh : g.en}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Reference Stats Bar */}
      <div className="mb-3 flex flex-wrap gap-3 font-mono text-xs font-medium text-slate-300">
        {highVal !== null && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-rose-400" />
            {isZh ? "区间最高" : "Period High"}: {highVal} {currency}
          </span>
        )}
        {ma200 !== null && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-amber-400" />
            {t(lang, "refMa200")}: {ma200} {currency}
          </span>
        )}
        {lowVal !== null && (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            {isZh ? "区间最低" : "Period Low"}: {lowVal} {currency}
          </span>
        )}
      </div>

      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="vgPriceGradDark" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.32} />
                <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.01} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" strokeOpacity={0.2} />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11, fill: "#94a3b8" }}
              stroke="#64748b"
              minTickGap={32}
            />
            <YAxis
              domain={["auto", "auto"]}
              tick={{ fontSize: 11, fill: "#94a3b8" }}
              stroke="#64748b"
              width={56}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: "#0f172a",
                borderRadius: "12px",
                borderColor: "#334155",
                color: "#f1f5f9",
                fontSize: "12px",
              }}
              formatter={(value: unknown, name: string) => [
                `${value} ${currency}`,
                name === "ma_200d"
                  ? t(lang, "refMa200")
                  : name === "high"
                  ? isZh
                    ? "最高"
                    : "High"
                  : name === "low"
                  ? isZh
                    ? "最低"
                    : "Low"
                  : isZh
                  ? "收盘价"
                  : "Close",
              ]}
            />
            {highVal !== null && (
              <ReferenceLine y={highVal} stroke="#fb7185" strokeDasharray="4 4" strokeWidth={1.2} />
            )}
            {lowVal !== null && (
              <ReferenceLine y={lowVal} stroke="#34d399" strokeDasharray="4 4" strokeWidth={1.2} />
            )}
            <Area
              type="monotone"
              dataKey="close"
              stroke="#38bdf8"
              strokeWidth={2.2}
              fill="url(#vgPriceGradDark)"
            />
            <Line
              type="monotone"
              dataKey="ma_200d"
              stroke="#fbbf24"
              strokeWidth={1.75}
              dot={false}
              connectNulls
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
};
