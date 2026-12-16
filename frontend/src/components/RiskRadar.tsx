import React from "react";
import { ExternalLink, Radar } from "lucide-react";
import { Language, RiskEvent, RiskSeverity } from "../types/report";
import { t } from "../i18n/translations";

interface Props {
  events: RiskEvent[];
  lang: Language;
}

const SEVERITY_STYLE: Record<RiskSeverity, string> = {
  HIGH: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
  MEDIUM: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
  LOW: "bg-slate-800 text-slate-300 ring-slate-700",
};

export const RiskRadar: React.FC<Props> = ({ events, lang }) => {
  return (
    <section className="space-y-3">
      <div className="flex items-center gap-2">
        <Radar className="h-4 w-4 text-cyan-400" />
        <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">
          {t(lang, "riskRadarTitle")}
        </h2>
      </div>

      {events.length === 0 ? (
        <div className="vg-card p-5 text-xs text-slate-400">{t(lang, "noRisks")}</div>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {events.map((ev, idx) => (
            <article
              key={`${ev.url}-${idx}`}
              className="vg-card flex flex-col justify-between p-4 transition hover:border-cyan-500/35"
            >
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ring-1 ${
                      SEVERITY_STYLE[ev.severity] || SEVERITY_STYLE.LOW
                    }`}
                  >
                    {ev.severity}
                  </span>
                  <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-[11px] font-semibold text-slate-300">
                    {ev.category}
                  </span>
                  <span className="ml-auto font-mono text-[11px] text-slate-500">
                    {ev.published_at ? ev.published_at.slice(0, 10) : ""}
                  </span>
                </div>
                <h3 className="mt-2 text-sm font-semibold text-slate-100">{ev.headline}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{ev.summary}</p>
              </div>

              <div className="mt-3 flex items-center justify-between border-t border-slate-800 pt-2.5 text-xs">
                <span className="font-medium text-slate-500">{ev.source}</span>
                <a
                  href={ev.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-semibold text-cyan-400 hover:text-cyan-300"
                >
                  {t(lang, "viewSource")}
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
};
