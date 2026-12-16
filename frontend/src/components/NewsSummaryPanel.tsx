import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ExternalLink,
  Lightbulb,
  Loader2,
  Minus,
  Newspaper,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { Language, NewsItem } from "../types/report";
import { t } from "../i18n/translations";
import { NewsSummaryResult, summarizeRecentNews } from "../lib/api";

interface Props {
  ticker: string;
  name: string;
  newsItems: NewsItem[];
  lang: Language;
  passcode?: string;
}

export const NewsSummaryPanel: React.FC<Props> = ({
  ticker,
  name,
  newsItems,
  lang,
  passcode,
}) => {
  const [summary, setSummary] = useState<NewsSummaryResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSummary(null);
    setError(null);
  }, [ticker, lang]);

  if (!newsItems.length) return null;

  const isZh = lang === "zh";

  const handleSummarize = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await summarizeRecentNews({
        ticker,
        name,
        language: lang,
        newsItems: newsItems.slice(0, 10),
        bypassPasscode: passcode,
      });
      setSummary(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : isZh ? "总结失败，请重试" : "Failed to summarize news.");
    } finally {
      setLoading(false);
    }
  };

  const sentimentStyle = (s: NewsSummaryResult["overall_sentiment"]) => {
    if (s === "POSITIVE") {
      return "bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/40";
    }
    if (s === "NEGATIVE") {
      return "bg-rose-500/15 text-rose-400 ring-1 ring-rose-500/40";
    }
    return "bg-amber-500/15 text-amber-400 ring-1 ring-amber-500/40";
  };

  const impactBadge = (impact: "POSITIVE" | "NEUTRAL" | "NEGATIVE") => {
    if (impact === "POSITIVE") {
      return (
        <span className="inline-flex shrink-0 items-center gap-0.5 rounded-md bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-bold text-emerald-500">
          <TrendingUp className="h-3 w-3" />
          {isZh ? "正面" : "Positive"}
        </span>
      );
    }
    if (impact === "NEGATIVE") {
      return (
        <span className="inline-flex shrink-0 items-center gap-0.5 rounded-md bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-bold text-rose-500">
          <TrendingDown className="h-3 w-3" />
          {isZh ? "负面" : "Negative"}
        </span>
      );
    }
    return (
      <span className="inline-flex shrink-0 items-center gap-0.5 rounded-md bg-slate-500/15 px-1.5 py-0.5 text-[10px] font-bold text-slate-400">
        <Minus className="h-3 w-3" />
        {isZh ? "中性" : "Neutral"}
      </span>
    );
  };

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Newspaper className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300">
            {t(lang, "latestNewsTitle")}
          </h2>
        </div>

        <button
          type="button"
          onClick={() => void handleSummarize()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-violet-500 to-cyan-500 px-3 py-1.5 text-xs font-bold text-white shadow-sm transition hover:brightness-110 disabled:opacity-50"
        >
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
          {loading
            ? isZh
              ? "正在分析资讯..."
              : "Summarizing..."
            : summary
            ? isZh
              ? "重新总结资讯"
              : "Re-summarize News"
            : isZh
            ? "AI 总结资讯与评价"
            : "AI Summarize & Rate News"}
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-500/35 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {summary && (
        <div className="vg-card space-y-4 border-violet-500/30 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-violet-400" />
              <h3 className="text-sm font-extrabold text-white">
                {isZh ? `${ticker} 近期资讯 AI 研判` : `${ticker} Recent News AI Synthesis`}
              </h3>
              <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${sentimentStyle(summary.overall_sentiment)}`}>
                {summary.sentiment_label}
              </span>
            </div>
            <span className="font-mono text-[10px] text-slate-400">
              {summary.model_used} · {(summary.latency_ms / 1000).toFixed(1)}s
            </span>
          </div>

          <p className="text-sm leading-relaxed text-slate-200">{summary.summary}</p>

          {summary.key_points.length > 0 && (
            <div className="space-y-2">
              {summary.key_points.map((pt, idx) => (
                <div
                  key={idx}
                  className="flex flex-col gap-1 rounded-xl border border-slate-700/60 bg-slate-900/50 px-3.5 py-2.5 sm:flex-row sm:items-start sm:gap-3"
                >
                  <div className="mt-0.5">{impactBadge(pt.impact)}</div>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-bold text-white">{pt.headline}</div>
                    <p className="mt-0.5 text-xs leading-relaxed text-slate-300">{pt.analysis}</p>
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/10 p-3.5">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-bold text-cyan-500">
              <Lightbulb className="h-3.5 w-3.5" />
              {isZh ? "基于资讯的投资建议参考" : "News-Driven Investment Perspective"}
            </div>
            <p className="text-xs leading-relaxed text-slate-200">{summary.investment_advice}</p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {newsItems.slice(0, 6).map((item, idx) => (
          <a
            key={`${item.url}-${idx}`}
            href={item.url}
            target="_blank"
            rel="noopener noreferrer"
            className="vg-card flex flex-col justify-between p-4 transition hover:border-cyan-500/40"
          >
            <div>
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span className="font-semibold text-cyan-500">{item.source}</span>
                <span className="font-mono">{item.published_at.slice(0, 10)}</span>
              </div>
              <h3 className="mt-1.5 text-sm font-semibold text-slate-100">{item.title}</h3>
              {item.snippet && (
                <p className="mt-1 line-clamp-2 text-xs text-slate-400">{item.snippet}</p>
              )}
            </div>
            <div className="mt-2.5 inline-flex items-center gap-1 text-xs font-semibold text-cyan-500">
              {t(lang, "viewSource")}
              <ExternalLink className="h-3 w-3" />
            </div>
          </a>
        ))}
      </div>
    </section>
  );
};
