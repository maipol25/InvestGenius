import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  Globe,
  Terminal,
} from "lucide-react";
import { AnalysisReport, Language } from "../types/report";
import { t } from "../i18n/translations";
import { exportReportAsMarkdown } from "../lib/api";

interface Props {
  report: AnalysisReport;
  lang: Language;
  defaultOpen?: boolean;
}

export const AgentTraceDrawer: React.FC<Props> = ({ report, lang, defaultOpen = false }) => {
  const [open, setOpen] = useState(defaultOpen);
  useEffect(() => {
    setOpen(defaultOpen);
  }, [defaultOpen]);

  const g = report.guardrail;
  const ca = report.currency_audit;

  return (
    <section className="vg-card overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-5 py-4 text-left transition hover:bg-slate-800/50"
      >
        <div className="flex items-center gap-3">
          {open ? (
            <ChevronDown className="h-4 w-4 text-slate-400" />
          ) : (
            <ChevronRight className="h-4 w-4 text-slate-400" />
          )}
          <Terminal className="h-4 w-4 text-cyan-400" />
          <div>
            <div className="text-sm font-bold text-slate-100">{t(lang, "auditDrawerTitle")}</div>
            <div className="text-xs text-slate-400">{t(lang, "auditDrawerHint")}</div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-mono text-xs font-semibold ring-1 ${
              g.passed
                ? "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30"
                : "bg-amber-500/15 text-amber-300 ring-amber-500/30"
            }`}
          >
            {g.passed ? (
              <CheckCircle2 className="h-3.5 w-3.5" />
            ) : (
              <AlertCircle className="h-3.5 w-3.5" />
            )}
            {g.matched_numbers_count}/{g.checked_numbers_count} · {g.retry_count} retry
          </span>
        </div>
      </button>

      {open && (
        <div className="space-y-5 border-t border-slate-800 px-5 py-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <div
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold ${
                  g.passed
                    ? "border-emerald-500/30 bg-emerald-950/40 text-emerald-300"
                    : "border-amber-500/30 bg-amber-950/40 text-amber-300"
                }`}
              >
                {g.passed ? t(lang, "guardrailVerified") : t(lang, "guardrailWarning")}:{" "}
                {g.matched_numbers_count}/{g.checked_numbers_count} numbers matched,{" "}
                {g.retry_count} retries, {g.invalid_urls.length} invalid URLs
              </div>

              {ca && (
                <div className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-500/30 bg-cyan-950/40 px-3 py-1.5 text-xs font-semibold text-cyan-300">
                  <Globe className="h-3.5 w-3.5" />
                  {t(lang, "fxAuditLabel")}: Trading {ca.trading_currency} | Reporting{" "}
                  {ca.reporting_currency} | FX {ca.fx_rate_applied.toFixed(4)}
                  {ca.normalized ? " (Normalized)" : ""}
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => exportReportAsMarkdown(report)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300"
            >
              <Download className="h-3.5 w-3.5" />
              {t(lang, "downloadMarkdown")}
            </button>
          </div>

          {g.warning && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-950/40 px-3.5 py-2.5 text-xs text-amber-200">
              {g.warning}
            </div>
          )}

          {report.valuation_thermometer.breakdown.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-400">
                {t(lang, "thermometerBreakdown")}
              </h3>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {report.valuation_thermometer.breakdown.map((b) => (
                  <div
                    key={b.component}
                    className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between font-semibold text-slate-200">
                      <span>{b.component}</span>
                      <span className="font-mono text-cyan-300">
                        {b.sub_score !== null ? `${b.sub_score.toFixed(1)}` : "N/A"} (w=
                        {Math.round(b.weight_effective * 100)}%)
                      </span>
                    </div>
                    <p className="mt-1 text-slate-400">{b.detail}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wide text-slate-400">
              {t(lang, "traceTableTitle")}
            </h3>
            <div className="overflow-x-auto rounded-xl border border-slate-800">
              <table className="min-w-full divide-y divide-slate-800 text-left text-xs">
                <thead className="bg-slate-950/80 font-semibold text-slate-400">
                  <tr>
                    <th className="px-3 py-2">{t(lang, "colNode")}</th>
                    <th className="px-3 py-2">{t(lang, "colAction")}</th>
                    <th className="px-3 py-2">{t(lang, "colSummary")}</th>
                    <th className="px-3 py-2">{t(lang, "colModel")}</th>
                    <th className="px-3 py-2">{t(lang, "colTokens")}</th>
                    <th className="px-3 py-2">{t(lang, "colLatency")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 bg-slate-900/60 text-slate-300">
                  {report.trace.map((ev, idx) => (
                    <tr key={idx}>
                      <td className="whitespace-nowrap px-3 py-2 font-semibold text-white">
                        {ev.node}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] text-cyan-400">
                        {ev.action}
                      </td>
                      <td className="px-3 py-2">{ev.summary}</td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] text-slate-400">
                        {ev.model_used || "deterministic"}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono tabular-nums">
                        {ev.prompt_tokens + ev.completion_tokens > 0
                          ? `${ev.prompt_tokens}+${ev.completion_tokens}`
                          : "-"}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono tabular-nums">
                        {ev.latency_ms}ms
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </section>
  );
};
