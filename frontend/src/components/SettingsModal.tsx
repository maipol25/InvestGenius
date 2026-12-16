import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  Database,
  Moon,
  Palette,
  Save,
  Settings,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import { Language, ViewMode } from "../types/report";
import {
  fetchRuntimeSettings,
  RuntimeSettings,
  updateRuntimeSettings,
} from "../lib/api";

export type AppTheme = "blue" | "light";

interface Props {
  open: boolean;
  onClose: () => void;
  lang: Language;
  onLangChange: (lang: Language) => void;
  theme: AppTheme;
  onThemeChange: (theme: AppTheme) => void;
  viewMode: ViewMode;
  onViewModeChange: (mode: ViewMode) => void;
  displayCurrency: "HKD" | "USD";
  onDisplayCurrencyChange: (ccy: "HKD" | "USD") => void;
  refreshIntervalSec: number;
  onRefreshIntervalChange: (sec: number) => void;
  passcode: string;
  onPasscodeChange: (val: string) => void;
  onClearLocalData: () => void;
}

const RECOMMENDED_MODELS = [
  "nvidia/nemotron-3.5-super-vl:free",
  "nvidia/nemotron-3.5-lightning:free",
  "google/gemma-4-31b-it:free",
  "z-ai/glm-5.3:free",
  "google/gemini-2.5-flash",
  "deepseek/deepseek-chat",
];

export const SettingsModal: React.FC<Props> = ({
  open,
  onClose,
  lang,
  onLangChange,
  theme,
  onThemeChange,
  viewMode,
  onViewModeChange,
  displayCurrency,
  onDisplayCurrencyChange,
  refreshIntervalSec,
  onRefreshIntervalChange,
  passcode,
  onPasscodeChange,
  onClearLocalData,
}) => {
  const isZh = lang === "zh";
  const [backendSettings, setBackendSettings] = useState<RuntimeSettings | null>(null);
  const [primaryModel, setPrimaryModel] = useState("");
  const [fallbackModels, setFallbackModels] = useState("");
  const [timeoutSec, setTimeoutSec] = useState(45);
  const [dailyLimit, setDailyLimit] = useState(3);
  const [newsProvider, setNewsProvider] = useState<"ddg_yf" | "tavily">("ddg_yf");
  const [tavilyKey, setTavilyKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setSavedNotice(false);
    setSaveError(null);
    setTavilyKey("");
    fetchRuntimeSettings()
      .then((s) => {
        setBackendSettings(s);
        setPrimaryModel(s.llm_primary_model);
        setFallbackModels(s.llm_fallback_models);
        setTimeoutSec(s.llm_timeout_seconds);
        setDailyLimit(s.daily_rate_limit_per_ip);
        setNewsProvider(s.news_provider === "tavily" ? "tavily" : "ddg_yf");
      })
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  const handleSaveBackend = async () => {
    setSaving(true);
    setSavedNotice(false);
    setSaveError(null);
    try {
      const updated = await updateRuntimeSettings({
        llm_primary_model: primaryModel,
        llm_fallback_models: fallbackModels,
        llm_timeout_seconds: timeoutSec,
        daily_rate_limit_per_ip: dailyLimit,
        news_provider: newsProvider,
        tavily_api_key: tavilyKey.trim() || undefined,
        admin_passcode: passcode || undefined,
      });
      setBackendSettings(updated);
      setTavilyKey("");
      setSavedNotice(true);
    } catch (err: unknown) {
      setSaveError((err as Error).message || "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-sm">
      <div className="vg-card flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <Settings className="h-4 w-4 text-sky-400" />
            <h2 className="text-base font-bold text-white">
              {isZh ? "平台设置 · 投资天才 InvestGenius" : "Platform Settings · InvestGenius"}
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

        {/* Body */}
        <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5 text-xs">
          {/* Section 1: Appearance & Experience */}
          <div className="space-y-3">
            <div className="flex items-center gap-2 font-bold uppercase tracking-wider text-sky-400">
              <Palette className="h-3.5 w-3.5" />
              {isZh ? "外观主题与浏览偏好" : "Appearance & Preferences"}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {/* Theme Switch */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-3 space-y-2">
                <div className="font-semibold text-slate-300">
                  {isZh ? "界面主题模式" : "Color Theme"}
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => onThemeChange("blue")}
                    className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 font-bold transition ${
                      theme === "blue"
                        ? "bg-sky-500 text-slate-950"
                        : "border border-slate-700 bg-slate-900 text-slate-300"
                    }`}
                  >
                    <Moon className="h-3.5 w-3.5" />
                    {isZh ? "深海蓝" : "Ocean Blue"}
                  </button>
                  <button
                    type="button"
                    onClick={() => onThemeChange("light")}
                    className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-2 font-bold transition ${
                      theme === "light"
                        ? "bg-sky-500 text-white"
                        : "border border-slate-700 bg-slate-900 text-slate-300"
                    }`}
                  >
                    <Sun className="h-3.5 w-3.5" />
                    {isZh ? "浅色模式" : "Light Mode"}
                  </button>
                </div>
              </div>

              {/* Language & View Mode */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-3 space-y-2">
                <div className="font-semibold text-slate-300">
                  {isZh ? "语言与视图模式" : "Language & View Mode"}
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={lang}
                    onChange={(e) => onLangChange(e.target.value as Language)}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-2 font-semibold text-slate-200"
                  >
                    <option value="zh">简体中文</option>
                    <option value="en">English</option>
                  </select>
                  <select
                    value={viewMode}
                    onChange={(e) => onViewModeChange(e.target.value as ViewMode)}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-2 font-semibold text-slate-200"
                  >
                    <option value="pro">{isZh ? "专业终端 Pro" : "Pro Terminal"}</option>
                    <option value="lite">{isZh ? "简易版 Lite" : "Lite Mode"}</option>
                  </select>
                </div>
              </div>

              {/* Currency */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-3 space-y-2">
                <div className="font-semibold text-slate-300">
                  {isZh ? "默认资产计价币种" : "Default Portfolio Currency"}
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => onDisplayCurrencyChange("HKD")}
                    className={`rounded-lg py-1.5 font-mono font-bold ${
                      displayCurrency === "HKD"
                        ? "bg-sky-500 text-slate-950"
                        : "border border-slate-700 bg-slate-900 text-slate-300"
                    }`}
                  >
                    HKD 港币
                  </button>
                  <button
                    type="button"
                    onClick={() => onDisplayCurrencyChange("USD")}
                    className={`rounded-lg py-1.5 font-mono font-bold ${
                      displayCurrency === "USD"
                        ? "bg-sky-500 text-slate-950"
                        : "border border-slate-700 bg-slate-900 text-slate-300"
                    }`}
                  >
                    USD 美元
                  </button>
                </div>
              </div>

              {/* Auto Quote Refresh */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-3 space-y-2">
                <div className="font-semibold text-slate-300">
                  {isZh ? "行情自动刷新频率" : "Live Quote Auto-Refresh"}
                </div>
                <select
                  value={refreshIntervalSec}
                  onChange={(e) => onRefreshIntervalChange(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-semibold text-slate-200"
                >
                  <option value={0}>{isZh ? "仅手动刷新" : "Manual only"}</option>
                  <option value={30}>{isZh ? "每 30 秒" : "Every 30 seconds"}</option>
                  <option value={60}>{isZh ? "每 60 秒（推荐）" : "Every 60 seconds"}</option>
                  <option value={180}>{isZh ? "每 3 分钟" : "Every 3 minutes"}</option>
                </select>
              </div>
            </div>
          </div>

          {/* Section 2: Backend AI Engine & System Status */}
          <div className="space-y-3 border-t border-slate-800 pt-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-bold uppercase tracking-wider text-sky-400">
                <Cpu className="h-3.5 w-3.5" />
                {isZh ? "后台 AI 引擎与系统状态" : "Backend AI Engine & Runtime Config"}
              </div>
              {backendSettings && (
                <div className="flex items-center gap-2 font-mono text-[11px]">
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 ${
                      backendSettings.database_connected
                        ? "bg-emerald-500/15 text-emerald-400"
                        : "bg-rose-500/15 text-rose-400"
                    }`}
                  >
                    <Database className="h-3 w-3" />
                    DB: {backendSettings.database_connected ? "OK" : "OFF"}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 ${
                      backendSettings.openrouter_configured
                        ? "bg-emerald-500/15 text-emerald-400"
                        : "bg-amber-500/15 text-amber-400"
                    }`}
                  >
                    OpenRouter: {backendSettings.openrouter_configured ? "Ready" : "No Key"}
                  </span>
                  <span className="rounded-full bg-sky-500/15 px-2 py-0.5 text-sky-400">
                    SEC EDGAR: Active
                  </span>
                </div>
              )}
            </div>

            <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
              <label className="block space-y-1">
                <span className="font-semibold text-slate-300">
                  {isZh ? "主 LLM 模型 (OpenRouter Slug)" : "Primary LLM Model"}
                </span>
                <input
                  list="ig-recommended-models"
                  value={primaryModel}
                  onChange={(e) => setPrimaryModel(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-white"
                />
                <datalist id="ig-recommended-models">
                  {RECOMMENDED_MODELS.map((m) => (
                    <option key={m} value={m} />
                  ))}
                </datalist>
              </label>

              <label className="block space-y-1">
                <span className="font-semibold text-slate-300">
                  {isZh ? "备选降级模型链 (逗号分隔)" : "Fallback Model Chain (comma-separated)"}
                </span>
                <input
                  type="text"
                  value={fallbackModels}
                  onChange={(e) => setFallbackModels(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 font-mono text-xs text-white"
                />
              </label>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <label className="block space-y-1">
                  <span className="font-semibold text-slate-300">
                    {isZh ? "单次超时 (秒)" : "Timeout (sec)"}
                  </span>
                  <input
                    type="number"
                    min={10}
                    max={180}
                    value={timeoutSec}
                    onChange={(e) => setTimeoutSec(Number(e.target.value))}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                  />
                </label>

                <label className="block space-y-1">
                  <span className="font-semibold text-slate-300">
                    {isZh ? "每日每IP限流次数" : "Daily IP Rate Limit"}
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={dailyLimit}
                    onChange={(e) => setDailyLimit(Number(e.target.value))}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                  />
                </label>

                <label className="block space-y-1">
                  <span className="font-semibold text-slate-300">
                    {isZh ? "管理员口令 (绕过限流)" : "Admin Passcode"}
                  </span>
                  <input
                    type="password"
                    value={passcode}
                    onChange={(e) => onPasscodeChange(e.target.value)}
                    placeholder="ADMIN_PASSCODE"
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                  />
                </label>
              </div>

              {/* Intelligence Source: SEC EDGAR + Tavily */}
              <div className="grid grid-cols-1 gap-3 border-t border-slate-800/80 pt-3 sm:grid-cols-2">
                <label className="block space-y-1">
                  <span className="font-semibold text-slate-300">
                    {isZh ? "舆情与权威情报源" : "News & Intel Provider"}
                  </span>
                  <select
                    value={newsProvider}
                    onChange={(e) => setNewsProvider(e.target.value as "ddg_yf" | "tavily")}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-semibold text-slate-200"
                  >
                    <option value="ddg_yf">
                      {isZh ? "免费组合 (SEC EDGAR + Yahoo + DDG)" : "Free (SEC EDGAR + Yahoo + DDG)"}
                    </option>
                    <option value="tavily">
                      {isZh ? "权威增强 (SEC EDGAR + Tavily 财经媒体)" : "Authoritative (SEC EDGAR + Tavily)"}
                    </option>
                  </select>
                </label>

                <label className="block space-y-1">
                  <span className="font-semibold text-slate-300">
                    {isZh ? "Tavily API Key（可选，留空保持当前）" : "Tavily API Key (Optional)"}
                    {backendSettings?.tavily_configured && (
                      <span className="ml-1.5 rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[10px] text-emerald-400">
                        {isZh ? "已配置" : "Configured"}
                      </span>
                    )}
                  </span>
                  <input
                    type="password"
                    value={tavilyKey}
                    onChange={(e) => setTavilyKey(e.target.value)}
                    placeholder={backendSettings?.tavily_configured ? "tvly-•••••••• (已保存)" : "tvly-..."}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-mono text-xs text-white"
                  />
                </label>
              </div>

              <div className="flex items-center justify-between pt-1">
                {saveError ? (
                  <span className="text-[11px] font-semibold text-rose-400">{saveError}</span>
                ) : savedNotice ? (
                  <span className="inline-flex items-center gap-1 text-emerald-400 font-semibold">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {isZh ? "后台运行配置已生效" : "Runtime settings applied"}
                  </span>
                ) : (
                  <span className="text-[11px] text-slate-500">
                    {isZh ? "实时生效于当前运行实例" : "Applies immediately to active backend instance"}
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => void handleSaveBackend()}
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-1.5 font-bold text-slate-950 hover:bg-sky-400 disabled:opacity-50"
                >
                  <Save className="h-3.5 w-3.5" />
                  {isZh ? "保存后台配置" : "Save Backend Config"}
                </button>
              </div>
            </div>
          </div>

          {/* Section 3: Local Data Management */}
          <div className="flex items-center justify-between border-t border-slate-800 pt-4">
            <div>
              <div className="font-semibold text-slate-300">
                {isZh ? "重置本地自选与持仓数据" : "Reset Local Watchlist & Portfolio"}
              </div>
              <div className="text-[11px] text-slate-500">
                {isZh ? "清空当前浏览器缓存的自选股、持仓与现金配置" : "Clears browser-saved watchlist, holdings, and cash"}
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                if (
                  window.confirm(
                    isZh ? "确定要清空本地自选股和持仓数据吗？" : "Reset local watchlist and holdings?"
                  )
                ) {
                  onClearLocalData();
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 font-semibold text-rose-400 hover:bg-rose-500/20"
            >
              <Trash2 className="h-3.5 w-3.5" />
              {isZh ? "清空数据" : "Reset Data"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
