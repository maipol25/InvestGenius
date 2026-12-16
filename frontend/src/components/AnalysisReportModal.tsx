import React, { useEffect } from "react";
import { CheckCircle2, FileText, ShieldCheck, Sparkles, X } from "lucide-react";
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
  streamLog,
  isFresh = false,
}) => {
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
  const invScore = Math.max(0, Math.min(100, Number((100 - report.valuation_thermometer.score).toFixed(1))));

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-3 backdrop-blur-sm sm:p-6"
      onClick={onClose}
    >
      <div
        className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-700/80 bg-[#081124] text-slate-100 shadow-2xl shadow-cyan-950/40"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-slate-800 bg-slate-950/80 px-5 py-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-500 text-slate-950">
              <FileText className="h-5 w-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-black text-white">
                  {isZh
                    ? `${report.ticker} · AI 深度投研分析`
                    : `${report.ticker} · AI Deep Research Report`}
                </h2>
                {isFresh && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[11px] font-bold text-emerald-300 ring-1 ring-emerald-500/40">
                    <Sparkles className="h-3 w-3" />
                    {isZh ? "刚刚生成" : "Freshly Generated"}
                  </span>
                )}
                <span className="rounded-md bg-cyan-500/15 px-2 py-0.5 font-mono text-[11px] font-bold text-cyan-300">
                  {isZh ? `投资评分 ${invScore}/100` : `Score ${invScore}/100`}
                </span>
                {report.guardrail.passed && (
                  <span className="inline-flex items-center gap-1 rounded-md bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                    <CheckCircle2 className="h-3 w-3" />
                    {isZh ? "护栏校验通过" : "Guardrail Verified"}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400">
                {report.name} · {report.current_price ?? "N/A"} {report.currency}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg border border-slate-700 bg-slate-900 p-1.5 text-slate-400 transition hover:border-slate-500 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {report.verdict_summary && (
            <section className="rounded-2xl border border-cyan-500/30 bg-cyan-950/25 p-4">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs font-bold text-cyan-300">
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
    </div>
  );
};
