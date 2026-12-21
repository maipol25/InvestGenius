import React from "react";
import { AlertTriangle, Award, FileText, Gauge, Loader2, Sparkles, Star } from "lucide-react";
import { AnalysisReport, EquityFundamentals, Language, QuoteItem } from "../types/report";
import { t } from "../i18n/translations";

interface Props {
  report: AnalysisReport;
  liveQuote?: QuoteItem;
  lang: Language;
  isPreset: boolean;
  isSnapshot: boolean;
  isWatchlisted: boolean;
  onToggleWatchlist: () => void;
  onRunAiAnalysis: () => void;
  interactiveMode?: boolean;
  onToggleInteractiveMode?: (enabled: boolean) => void;
  hasAiReport?: boolean;
  isFreshAiReport?: boolean;
  onOpenAiReport?: () => void;
  isLoading: boolean;
}

export const ValuationThermometer: React.FC<Props> = ({
  report,
  liveQuote,
  lang,
  isPreset,
  isSnapshot,
  isWatchlisted,
  onToggleWatchlist,
  onRunAiAnalysis,
  interactiveMode = false,
  onToggleInteractiveMode,
  hasAiReport = false,
  isFreshAiReport = false,
  onOpenAiReport,
  isLoading,
}) => {
  const { valuation_thermometer: th } = report;
  const rawTemp = Math.max(0, Math.min(100, th.score));
  const safetyScore =
    th.valuation_safety_score !== undefined && th.valuation_safety_score !== null
      ? th.valuation_safety_score
      : Number((100 - rawTemp).toFixed(1));
  const qualityScore = th.quality_score ?? null;
  const completeness =
    th.data_completeness_pct !== undefined && th.data_completeness_pct !== null
      ? th.data_completeness_pct
      : qualityScore === null
      ? 0
      : 100;
  const isLowConfidence = qualityScore === null || completeness <= 50;
  const rawComposite =
    th.composite_score !== undefined && th.composite_score !== null
      ? th.composite_score
      : isLowConfidence
      ? Math.min(55, safetyScore)
      : safetyScore;
  const score = Math.max(0, Math.min(100, isLowConfidence ? Math.min(55, rawComposite) : rawComposite));
  const valueTrapWarning =
    th.value_trap_warning ??
    (isLowConfidence
      ? lang === "zh"
        ? `数据完整度偏低（${completeness}%），已触发置信度封顶（上限 55 分）。`
        : `Low data completeness (${completeness}%), composite score capped at 55.`
      : null);

  const quadrant =
    th.quadrant ??
    (isLowConfidence
      ? "LOW_CONFIDENCE"
      : qualityScore !== null && qualityScore >= 75 && safetyScore >= 65
      ? "GOLDEN_ZONE"
      : qualityScore !== null && qualityScore >= 75 && safetyScore < 65
      ? "QUALITY_EXPENSIVE"
      : qualityScore !== null && qualityScore >= 55 && safetyScore >= 70
      ? "VALUE_CASH_COW"
      : qualityScore !== null && qualityScore < 55 && safetyScore >= 70
      ? "VALUE_TRAP"
      : "BALANCED");

  const quadrantMeta: Record<
    string,
    { labelZh: string; labelEn: string; pill: string }
  > = {
    GOLDEN_ZONE: {
      labelZh: "黄金击球区 · 好公司+好价格",
      labelEn: "Golden Zone · Quality + Value",
      pill: "bg-emerald-500/15 text-emerald-500 ring-1 ring-emerald-500/40",
    },
    QUALITY_EXPENSIVE: {
      labelZh: "好公司偏贵 · 放自选等回调",
      labelEn: "Quality but Rich · Wait for Pullback",
      pill: "bg-amber-500/15 text-amber-500 ring-1 ring-amber-500/40",
    },
    VALUE_CASH_COW: {
      labelZh: "低估现金牛 / 转型观察",
      labelEn: "Undervalued Cash Cow / Watch",
      pill: "bg-sky-500/15 text-sky-500 ring-1 ring-sky-500/40",
    },
    VALUE_TRAP: {
      labelZh: "高危价值陷阱 · 谨防接飞刀",
      labelEn: "Value Trap Risk · Caution",
      pill: "bg-rose-500/15 text-rose-500 ring-1 ring-rose-500/40",
    },
    LOW_CONFIDENCE: {
      labelZh: "数据待核实 · 置信度封顶",
      labelEn: "Low Confidence · Capped",
      pill: "bg-amber-500/15 text-amber-500 ring-1 ring-amber-500/40",
    },
    BALANCED: {
      labelZh: "中性均衡区 · 分批观察",
      labelEn: "Balanced · Neutral Watch",
      pill: "bg-slate-500/15 text-slate-400 ring-1 ring-slate-500/30",
    },
  };
  const qMeta = quadrantMeta[quadrant] ?? quadrantMeta.BALANCED;

  const displayPrice = liveQuote?.price ?? report.current_price;
  const dayChange = liveQuote?.change ?? null;
  const dayPct = liveQuote?.change_pct ?? null;

  const effectiveZone =
    quadrant === "VALUE_TRAP" || score < 35
      ? "HOT"
      : quadrant === "GOLDEN_ZONE" || (quadrant === "VALUE_CASH_COW" && score >= 65)
      ? "COOL"
      : "FAIR";

  const zoneMeta =
    effectiveZone === "COOL"
      ? {
          colorText: "text-emerald-400",
          bgSoft: "bg-emerald-950/40 border-emerald-500/30",
          badgeBg: qMeta.pill,
          badgeText: lang === "zh" ? qMeta.labelZh : qMeta.labelEn,
          label: valueTrapWarning ?? t(lang, "zoneCool"),
          Icon: Award,
        }
      : effectiveZone === "HOT"
      ? {
          colorText: "text-rose-400",
          bgSoft: "bg-rose-950/40 border-rose-500/30",
          badgeBg: qMeta.pill,
          badgeText: lang === "zh" ? qMeta.labelZh : qMeta.labelEn,
          label: valueTrapWarning ?? t(lang, "zoneHot"),
          Icon: AlertTriangle,
        }
      : {
          colorText: "text-amber-400",
          bgSoft: "bg-amber-950/35 border-amber-500/30",
          badgeBg: qMeta.pill,
          badgeText: lang === "zh" ? qMeta.labelZh : qMeta.labelEn,
          label: valueTrapWarning ?? t(lang, "zoneFair"),
          Icon: valueTrapWarning ? AlertTriangle : Gauge,
        };

  const ZoneIcon = zoneMeta.Icon;
  const equityPeNote =
    report.asset_type === "EQUITY" &&
    (report.fundamentals as EquityFundamentals).trailing_pe_status !== "NORMAL"
      ? (report.fundamentals as EquityFundamentals).trailing_pe_note
      : null;

  return (
    <section className="vg-card p-6">
      <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
        {/* Left: Asset Identity + Live Price + On-Demand AI Trigger */}
        <div className="flex-1 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-2xl font-black tracking-tight text-white">
              {report.ticker}
            </span>
            <span className="text-base font-medium text-slate-400">{report.name}</span>
            <span
              className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-bold ${
                report.asset_type === "ETF"
                  ? "bg-indigo-500/15 text-indigo-300 ring-1 ring-indigo-500/30"
                  : "bg-cyan-500/15 text-cyan-300 ring-1 ring-cyan-500/30"
              }`}
            >
              {report.asset_type}
            </span>
            <span
              className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${
                isSnapshot
                  ? "bg-sky-500/15 text-sky-300 ring-1 ring-sky-500/30"
                  : isPreset
                  ? "bg-slate-800 text-slate-300 ring-1 ring-slate-700"
                  : "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
              }`}
            >
              {isSnapshot
                ? t(lang, "snapshotBadge")
                : isPreset
                ? t(lang, "presetBadge")
                : t(lang, "liveBadge")}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="font-mono text-3xl font-extrabold tabular-nums text-white">
              {displayPrice !== null
                ? displayPrice.toLocaleString(undefined, {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                  })
                : "N/A"}{" "}
              <span className="text-sm font-semibold text-slate-400">{report.currency}</span>
            </div>

            {dayPct !== null && (
              <span
                className={`rounded-lg px-2.5 py-1 font-mono text-xs font-bold tabular-nums ${
                  dayPct >= 0
                    ? "bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30"
                    : "bg-rose-500/15 text-rose-400 ring-1 ring-rose-500/30"
                }`}
              >
                {dayChange !== null ? `${dayChange >= 0 ? "+" : ""}${dayChange.toFixed(2)} ` : ""}
                ({dayPct >= 0 ? "+" : ""}
                {dayPct.toFixed(2)}%)
              </span>
            )}

            <button
              type="button"
              onClick={onToggleWatchlist}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                isWatchlisted
                  ? "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/40 hover:bg-amber-500/25"
                  : "border border-slate-700 bg-slate-800/80 text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300"
              }`}
            >
              <Star
                className={`h-3.5 w-3.5 ${isWatchlisted ? "fill-amber-400 text-amber-400" : ""}`}
              />
              {isWatchlisted ? t(lang, "inWatchlist") : t(lang, "addToWatchlist")}
            </button>

            {onToggleInteractiveMode && (
              <label
                className={`inline-flex cursor-pointer select-none items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                  interactiveMode
                    ? "border-amber-500/60 bg-amber-500/15 text-amber-500"
                    : "border-slate-700/80 bg-slate-800/70 text-slate-300 hover:border-amber-500/50"
                }`}
                title={
                  lang === "zh"
                    ? "开启后，初筛完行情与新闻会先暂停，由你指定本次分析重点后再接着生成报告"
                    : "Pause after initial scan so you can pick the analytical focus before generating the report"
                }
              >
                <input
                  type="checkbox"
                  checked={interactiveMode}
                  onChange={(e) => onToggleInteractiveMode(e.target.checked)}
                  className="h-3.5 w-3.5 accent-amber-500"
                />
                <span>{lang === "zh" ? "指定分析重点" : "Custom Focus"}</span>
              </label>
            )}

            <button
              type="button"
              onClick={onRunAiAnalysis}
              disabled={isLoading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-cyan-500 to-emerald-500 px-3.5 py-1.5 text-xs font-extrabold text-slate-950 shadow-[0_0_15px_rgba(6,182,212,0.3)] transition hover:brightness-110 disabled:opacity-50"
            >
              {isLoading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {isLoading
                ? t(lang, "analyzingBtn")
                : isSnapshot
                ? t(lang, "runAiBtn")
                : t(lang, "rerunLive")}
            </button>

            {hasAiReport && onOpenAiReport && (
              <button
                type="button"
                onClick={onOpenAiReport}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                  isFreshAiReport
                    ? "animate-bounce bg-violet-600 text-white shadow-[0_0_18px_rgba(124,58,237,0.5)] ring-2 ring-violet-300/70 hover:bg-violet-500"
                    : "border border-violet-500/50 bg-violet-600 text-white shadow-sm hover:bg-violet-500"
                }`}
              >
                <FileText className="h-3.5 w-3.5" />
                {isFreshAiReport
                  ? lang === "zh"
                    ? "查看刚生成的 AI 分析"
                    : "View New AI Analysis"
                  : lang === "zh"
                  ? "查看 AI 分析报告"
                  : "View AI Report"}
                {isFreshAiReport && (
                  <span className="ml-0.5 h-2 w-2 rounded-full bg-emerald-300" />
                )}
              </button>
            )}
          </div>

          {report.verdict_summary ? (
            <p className="max-w-3xl text-sm leading-relaxed text-slate-300">
              {report.verdict_summary}
            </p>
          ) : (
            <p className="max-w-3xl text-xs leading-relaxed text-cyan-200/80">
              {t(lang, "snapshotCtaDesc")}
            </p>
          )}

          {equityPeNote && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-950/35 px-3.5 py-2.5 text-xs text-amber-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
              <div>
                <span className="font-semibold">{t(lang, "peSafeguardLabel")}: </span>
                {equityPeNote}
              </div>
            </div>
          )}
        </div>

        {/* Right: Investment Score Gauge (0-100, higher = more attractive entry) */}
        <div className={`w-full rounded-2xl border p-4 lg:w-80 ${zoneMeta.bgSoft}`}>
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="text-xs font-bold tracking-wide text-slate-200">
                {t(lang, "thermometerTitle")}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">
                {t(lang, "thermometerSubtitle")}
              </div>
            </div>
            <ZoneIcon className={`mt-0.5 h-4 w-4 shrink-0 ${zoneMeta.colorText}`} />
          </div>

          <div className="mt-2.5 flex items-baseline gap-2">
            <span className={`font-mono text-4xl font-black tabular-nums ${zoneMeta.colorText}`}>
              {score.toFixed(1)}
            </span>
            <span className="font-mono text-sm font-semibold text-slate-500">/ 100</span>
            <span
              className={`ml-auto rounded-md px-2 py-0.5 text-xs font-bold ${zoneMeta.badgeBg}`}
            >
              {zoneMeta.badgeText}
            </span>
          </div>

          <div className="relative mt-3">
            <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-800">
              <div className="h-full w-[35%] bg-rose-500/85" />
              <div className="h-full w-[30%] bg-amber-400/80" />
              <div className="h-full w-[35%] bg-emerald-500/80" />
            </div>
            <div
              className="absolute -top-1 h-5 w-1.5 -translate-x-1/2 rounded-full bg-white shadow-[0_0_10px_rgba(255,255,255,0.85)] ring-2 ring-slate-950 transition-all duration-500"
              style={{ left: `${score}%` }}
            />
            <div className="mt-1.5 flex justify-between font-mono text-[10px] font-medium text-slate-400">
              <span>{t(lang, "scoreScaleLow")}</span>
              <span>35</span>
              <span>65</span>
              <span>{lang === "zh" ? "100 优" : "100 Strong"}</span>
            </div>
          </div>

          {/* 2D Sub-Scores Breakdown: Quality x Valuation Safety + Completeness */}
          <div className="mt-3 grid grid-cols-3 gap-1.5 rounded-xl border border-slate-700/60 bg-slate-900/60 p-2 text-center">
            <div>
              <div className="text-[10px] text-slate-400">{lang === "zh" ? "公司质量" : "Quality"}</div>
              <div className="font-mono text-xs font-bold text-slate-200">
                {qualityScore !== null ? qualityScore.toFixed(0) : "N/A"}
              </div>
            </div>
            <div className="border-x border-slate-700/60">
              <div className="text-[10px] text-slate-400">{lang === "zh" ? "估值安全" : "Safety"}</div>
              <div className="font-mono text-xs font-bold text-slate-200">
                {safetyScore.toFixed(0)}
              </div>
            </div>
            <div>
              <div className="text-[10px] text-slate-400">{lang === "zh" ? "数据完整" : "Data"}</div>
              <div
                className={`font-mono text-xs font-bold ${
                  completeness >= 75
                    ? "text-emerald-400"
                    : completeness >= 50
                    ? "text-amber-400"
                    : "text-rose-400"
                }`}
              >
                {completeness}%
              </div>
            </div>
          </div>

          <p className={`mt-2.5 text-xs font-medium leading-relaxed ${zoneMeta.colorText}`}>
            {zoneMeta.label}
          </p>
        </div>
      </div>
    </section>
  );
};
