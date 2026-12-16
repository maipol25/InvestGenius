import React from "react";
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

interface Props {
  report: AnalysisReport;
  lang: Language;
}

export const PriceRangeChart: React.FC<Props> = ({ report, lang }) => {
  const { price_history: history, fundamentals, currency } = report;
  if (!history || history.length === 0) return null;

  const high3y = fundamentals.high_3y;
  const low3y = fundamentals.low_3y;
  const ma200 = fundamentals.ma_200d;

  return (
    <section className="vg-card p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold uppercase tracking-wider text-slate-200">
            {t(lang, "chartTitle")}
          </h2>
          <p className="text-xs text-slate-400">{t(lang, "chartSubtitle")}</p>
        </div>
        <div className="flex flex-wrap gap-3 font-mono text-xs font-medium text-slate-300">
          {high3y !== null && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-rose-400" />
              {t(lang, "refHigh3y")}: {high3y} {currency}
            </span>
          )}
          {ma200 !== null && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-amber-400" />
              {t(lang, "refMa200")}: {ma200} {currency}
            </span>
          )}
          {low3y !== null && (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              {t(lang, "refLow3y")}: {low3y} {currency}
            </span>
          )}
        </div>
      </div>

      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={history} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="vgPriceGradDark" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.32} />
                <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.01} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 11, fill: "#94a3b8" }}
              stroke="#334155"
              minTickGap={36}
            />
            <YAxis
              domain={["auto", "auto"]}
              tick={{ fontSize: 11, fill: "#94a3b8" }}
              stroke="#334155"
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
                name === "ma_200d" ? t(lang, "refMa200") : "Close",
              ]}
            />
            {high3y !== null && (
              <ReferenceLine y={high3y} stroke="#fb7185" strokeDasharray="4 4" strokeWidth={1.2} />
            )}
            {low3y !== null && (
              <ReferenceLine y={low3y} stroke="#34d399" strokeDasharray="4 4" strokeWidth={1.2} />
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
