import React from "react";
import { AssetType, CompounderCard, Language, TrafficLightStatus } from "../types/report";
import { t } from "../i18n/translations";

interface Props {
  cards: CompounderCard[];
  assetType: AssetType;
  lang: Language;
}

const STATUS_STYLES: Record<
  TrafficLightStatus,
  { dot: string; badge: string; border: string }
> = {
  GREEN: {
    dot: "bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]",
    badge: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
    border: "border-slate-800/90 hover:border-emerald-500/40",
  },
  YELLOW: {
    dot: "bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.75)]",
    badge: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
    border: "border-slate-800/90 hover:border-amber-500/40",
  },
  RED: {
    dot: "bg-rose-400 shadow-[0_0_8px_rgba(251,113,133,0.8)]",
    badge: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
    border: "border-slate-800/90 hover:border-rose-500/40",
  },
  NA: {
    dot: "bg-slate-500",
    badge: "bg-slate-800 text-slate-400 ring-slate-700",
    border: "border-slate-800/90",
  },
};

export const CompounderCards: React.FC<Props> = ({ cards, assetType, lang }) => {
  return (
    <section className="space-y-3">
      <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">
        {assetType === "ETF" ? t(lang, "etfSectionTitle") : t(lang, "qualitySectionTitle")}
      </h2>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((card) => {
          const style = STATUS_STYLES[card.status] || STATUS_STYLES.NA;
          return (
            <div
              key={card.key}
              className={`flex flex-col justify-between rounded-2xl border bg-slate-900/75 p-4 backdrop-blur-md transition ${style.border}`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-400">{card.title}</span>
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ring-1 ${style.badge}`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} />
                    {card.status}
                  </span>
                </div>
                <div className="mt-2.5 font-mono text-xl font-extrabold tracking-tight tabular-nums text-white">
                  {card.value_display}
                </div>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-slate-400">{card.analogy}</p>
            </div>
          );
        })}
      </div>
    </section>
  );
};
