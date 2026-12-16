import React from "react";
import { RotateCcw, SlidersHorizontal, X } from "lucide-react";
import { Language, StrategyPlaybook } from "../types/report";
import { t } from "../i18n/translations";

interface Props {
  open: boolean;
  onClose: () => void;
  strategy: StrategyPlaybook;
  onChange: (updated: StrategyPlaybook) => void;
  onReset: () => void;
  passcode: string;
  onPasscodeChange: (val: string) => void;
  lang: Language;
}

export const StrategyDrawer: React.FC<Props> = ({
  open,
  onClose,
  strategy,
  onChange,
  onReset,
  passcode,
  onPasscodeChange,
  lang,
}) => {
  if (!open) return null;

  const updateRule = <K extends keyof StrategyPlaybook["quant_rules"]>(
    key: K,
    value: StrategyPlaybook["quant_rules"][K]
  ) => {
    onChange({
      ...strategy,
      quant_rules: { ...strategy.quant_rules, [key]: value },
    });
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-md flex-col border-l border-slate-800 bg-slate-950 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-cyan-400" />
            <h2 className="text-base font-bold text-slate-100">
              {t(lang, "strategyDrawerTitle")}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          <p className="text-xs leading-relaxed text-slate-400">
            {t(lang, "strategyDrawerDesc")}
          </p>

          <div className="grid grid-cols-2 gap-3">
            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-300">{t(lang, "maxTemp")}</span>
              <input
                type="number"
                min={0}
                max={100}
                value={strategy.quant_rules.max_valuation_temp}
                onChange={(e) => updateRule("max_valuation_temp", Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-sm text-white"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-300">{t(lang, "maxFairPe")}</span>
              <input
                type="number"
                min={1}
                step={0.5}
                value={strategy.quant_rules.max_fair_pe}
                onChange={(e) => updateRule("max_fair_pe", Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-sm text-white"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-300">{t(lang, "minRoe")}</span>
              <input
                type="number"
                step={0.5}
                value={strategy.quant_rules.min_roe_pct}
                onChange={(e) => updateRule("min_roe_pct", Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-sm text-white"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-300">
                {t(lang, "minRevGrowth")}
              </span>
              <input
                type="number"
                step={0.5}
                value={strategy.quant_rules.min_revenue_growth_pct}
                onChange={(e) => updateRule("min_revenue_growth_pct", Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-sm text-white"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-xs font-semibold text-slate-300">
                {t(lang, "maxDebtEquity")}
              </span>
              <input
                type="number"
                min={0}
                step={0.1}
                value={strategy.quant_rules.max_debt_to_equity}
                onChange={(e) => updateRule("max_debt_to_equity", Number(e.target.value))}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-sm text-white"
              />
            </label>

            <label className="flex items-center gap-2 pt-5">
              <input
                type="checkbox"
                checked={strategy.quant_rules.require_positive_fcf}
                onChange={(e) => updateRule("require_positive_fcf", e.target.checked)}
                className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-cyan-500"
              />
              <span className="text-xs font-semibold text-slate-300">
                {t(lang, "requirePositiveFcf")}
              </span>
            </label>
          </div>

          <label className="block space-y-1.5">
            <span className="text-xs font-semibold text-slate-300">
              {t(lang, "customFocusLabel")}
            </span>
            <textarea
              rows={3}
              value={strategy.custom_focus}
              onChange={(e) => onChange({ ...strategy, custom_focus: e.target.value })}
              placeholder={t(lang, "customFocusPlaceholder")}
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs leading-relaxed text-white placeholder:text-slate-500"
            />
          </label>

          <label className="block space-y-1.5 border-t border-slate-800 pt-4">
            <span className="text-xs font-semibold text-slate-300">{t(lang, "passcodeLabel")}</span>
            <input
              type="password"
              value={passcode}
              onChange={(e) => onPasscodeChange(e.target.value)}
              placeholder={t(lang, "passcodePlaceholder")}
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder:text-slate-500"
            />
          </label>
        </div>

        <div className="flex items-center justify-between border-t border-slate-800 px-5 py-3.5">
          <button
            type="button"
            onClick={onReset}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-semibold text-slate-300 hover:bg-slate-800"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {t(lang, "resetDefaults")}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-cyan-500 px-4 py-1.5 text-xs font-bold text-slate-950 hover:bg-cyan-400"
          >
            {t(lang, "applyAndClose")}
          </button>
        </div>
      </div>
    </div>
  );
};
