import React from "react";
import { ShieldAlert, Sparkles, TrendingDown, TrendingUp } from "lucide-react";
import { DebatePoint, Language } from "../types/report";
import { t } from "../i18n/translations";

interface Props {
  bullCase: DebatePoint[];
  bearCase: DebatePoint[];
  crossNotes: string[];
  lang: Language;
}

export const BullBearDebate: React.FC<Props> = ({
  bullCase,
  bearCase,
  crossNotes,
  lang,
}) => {
  return (
    <section className="space-y-4">
      <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">
        {t(lang, "debateTitle")}
      </h2>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Bull Card */}
        <div className="rounded-2xl border border-emerald-500/25 bg-emerald-950/20 p-5 backdrop-blur-md">
          <div className="mb-3 flex items-center gap-2 text-sm font-bold text-emerald-400">
            <TrendingUp className="h-4 w-4" />
            {t(lang, "bullHeading")}
          </div>
          <ul className="space-y-3">
            {bullCase.map((item, idx) => (
              <li
                key={idx}
                className="rounded-xl border border-emerald-500/15 bg-slate-900/80 p-3.5"
              >
                <div className="text-sm font-semibold text-slate-100">{item.title}</div>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{item.detail}</p>
              </li>
            ))}
          </ul>
        </div>

        {/* Bear Card */}
        <div className="rounded-2xl border border-rose-500/25 bg-rose-950/20 p-5 backdrop-blur-md">
          <div className="mb-3 flex items-center gap-2 text-sm font-bold text-rose-400">
            <TrendingDown className="h-4 w-4" />
            {t(lang, "bearHeading")}
          </div>
          <ul className="space-y-3">
            {bearCase.map((item, idx) => (
              <li
                key={idx}
                className="rounded-xl border border-rose-500/15 bg-slate-900/80 p-3.5"
              >
                <div className="text-sm font-semibold text-slate-100">{item.title}</div>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{item.detail}</p>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {crossNotes.length > 0 && (
        <div className="vg-card p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-cyan-400">
            <Sparkles className="h-4 w-4" />
            {t(lang, "crossCheckHeading")}
          </div>
          <ul className="space-y-1.5 text-xs leading-relaxed text-slate-300">
            {crossNotes.map((note, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
                <span>{note}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
};
