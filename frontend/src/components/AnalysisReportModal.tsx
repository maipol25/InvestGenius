import React, { useEffect, useState } from "react";
import { CheckCircle2, FileText, Maximize2, Minimize2, ShieldCheck, Sparkles, X } from "lucide-react";
import { AnalysisReport, Language, StreamProgressItem } from "../types/report";
import { BullBearDebate } from "./BullBearDebate";
import { RiskRadar } from "./RiskRadar";
import { AgentTraceDrawer } from "./AgentTraceDrawer";

interface Props {
  open: boolean;
  onClose: () => void;
  report: AnalysisReport | null;
  lang: Language;
  streamLog: StreamProgressItem[];
  isFresh?: boolean;
}

export const AnalysisReportModal: React.FC<Props> = ({
  open,
  onClose,
  report,
  lang,
  isFresh = false,
}) => {
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open || !report) return null;

  const isZh = lang === "zh";
  const invScore = Math.max(
    0,
    Math.min(100, Number((100 - report.valuation_thermometer.score).toFixed(1)))
  );

  return (
    <div
      className={`fixed bottom-5 left-5 z-40 flex flex-col overflow-hidden rounded-2xl border border-slate-700/80 bg-slate-950/95 shadow-2xl backdrop-blur-xl transition-all duration-200 ${
        expanded
          ? "h-[min(86vh,820px)] w-[min(780px,calc(100vw-460px))] min-w-[340px] max-w-[94vw]"
          : "h-[min(76vh,680px)] w-[min(560px,calc(100vw-460px))] min-w-[340px] max-w-[92vw]"
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-slate-800 bg-slate-900/95 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-500 text-slate-950">
            <FileText className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <h2 className="truncate text-sm font-black text-white">
                {isZh
                  ? `${report.ticker} · AI 深度投研分析`
                  : `${report.ticker} · AI Deep Research`}
              </h2>
              {isFresh && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-bold text-emerald-400 ring-1 ring-emerald-500/40">
                  <Sparkles className="h-2.5 w-2.5" />
                  {isZh ? "刚生成" : "New"}
                </span>
              )}
              <span className="rounded-md bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-cyan-500">
                {invScore}/100
              </span>
              {report.guardrail.passed && (
                <span className="inline-flex items-center gap-1 rounded-md bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-500">
                  <CheckCircle2 className="h-3 w-3" />
                  {isZh ? "护栏通过" : "Verified"}
                </span>
              )}
            </div>
            <p className="truncate text-[11px] text-slate-400">
              {report.name} · {report.current_price ?? "N/A"} {report.currency}
              {isZh ? "（可同时在右侧使用 AI 助手）" : " (Use AI Copilot on the right)"}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            title={expanded ? (isZh ? "缩小窗口" : "Shrink") : isZh ? "放大窗口" : "Expand"}
            className="rounded-lg border border-slate-700 bg-slate-900 p-1.5 text-slate-400 transition hover:text-white"
          >
            {expanded ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg border border-slate-700 bg-slate-900 p-1.5 text-slate-400 transition hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Scrollable Body */}
      <div className="flex-1 space-y-4 overflow-y-auto bg-slate-950/90 p-4">
        {report.verdict_summary && (
          <section className="vg-card p-4">
            <div className="mb-1.5 flex items-center gap-1.5 text-xs font-bold text-cyan-500">
              <ShieldCheck className="h-4 w-4" />
              {isZh ? "核心投研结论" : "Core Investment Verdict"}
            </div>
            <p className="text-sm leading-relaxed text-slate-200">{report.verdict_summary}</p>
          </section>
        )}

        <BullBearDebate
          bullCase={report.bull_case}
          bearCase={report.bear_case}
          crossNotes={report.cross_verification_notes}
          lang={lang}
        />

        <RiskRadar events={report.risk_radar} lang={lang} />

        <AgentTraceDrawer report={report} lang={lang} defaultOpen={false} />
      </div>
    </div>
  );
};
