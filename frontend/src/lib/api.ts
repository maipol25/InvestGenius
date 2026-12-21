import {
  AnalysisReport,
  ChatMessage,
  Language,
  PortfolioPosition,
  QuoteItem,
  SearchResultItem,
  StrategyPlaybook,
  WatchlistEntry,
} from "../types/report";

export interface AuthStatus {
  auth_required: boolean;
  authenticated: boolean;
  username: string | null;
  role: string | null;
}

export async function fetchAuthStatus(): Promise<AuthStatus> {
  try {
    const res = await fetch("/api/auth/status", { credentials: "same-origin" });
    if (!res.ok) {
      return { auth_required: false, authenticated: true, username: null, role: "local" };
    }
    return res.json();
  } catch {
    return { auth_required: false, authenticated: true, username: null, role: "local" };
  }
}

export async function loginSuperAccount(
  username: string,
  password: string
): Promise<{ authenticated: boolean; username: string; role: string }> {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) {
    let msg = "Invalid username or password.";
    try {
      const data = await res.json();
      if (data?.detail) msg = String(data.detail);
    } catch {
      // keep default
    }
    throw new Error(msg);
  }
  return res.json();
}

export async function logoutAccount(): Promise<void> {
  await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
}

export interface PrivatePortfolioResponse {
  enabled: boolean;
  cash_hkd?: number;
  positions?: PortfolioPosition[];
  watchlist?: WatchlistEntry[];
}

export async function fetchPrivatePortfolio(): Promise<PrivatePortfolioResponse> {
  try {
    const res = await fetch("/api/portfolio/private", { credentials: "same-origin" });
    if (!res.ok) return { enabled: false };
    return res.json();
  } catch {
    return { enabled: false };
  }
}

export async function savePrivatePortfolio(payload: {
  cash_hkd: number;
  positions: PortfolioPosition[];
  watchlist: WatchlistEntry[];
}): Promise<boolean> {
  try {
    const res = await fetch("/api/portfolio/private", {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) return false;
    const data = await res.json();
    return Boolean(data?.saved);
  } catch {
    return false;
  }
}

export async function fetchStrategies(): Promise<StrategyPlaybook[]> {
  const res = await fetch("/api/strategies");
  if (!res.ok) throw new Error(`Failed to fetch strategies (${res.status})`);
  return res.json();
}

export async function fetchPresets(lang: Language): Promise<AnalysisReport[]> {
  const res = await fetch(`/api/presets?lang=${lang}`);
  if (!res.ok) throw new Error(`Failed to fetch presets (${res.status})`);
  return res.json();
}

export async function searchTickers(query: string): Promise<SearchResultItem[]> {
  const q = query.trim();
  if (!q) return [];
  const res = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
  if (!res.ok) return [];
  return res.json();
}

export async function fetchBatchQuotes(tickers: string[]): Promise<Record<string, QuoteItem>> {
  if (!tickers.length) return {};
  const res = await fetch("/api/quotes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tickers }),
  });
  if (!res.ok) return {};
  return res.json();
}

export async function fetchUsdHkdRate(): Promise<number> {
  try {
    const res = await fetch("/api/fx/usd-hkd");
    if (!res.ok) return 7.78;
    const data = await res.json();
    return typeof data.rate === "number" ? data.rate : 7.78;
  } catch {
    return 7.78;
  }
}

export interface FilteredHistoryResponse {
  ticker: string;
  range: "1m" | "6m" | "1y" | "3y" | "5y" | "10y" | "max";
  granularity: "day" | "week" | "month" | "year";
  high: number | null;
  low: number | null;
  change_pct: number | null;
  points: Array<{
    date: string;
    close: number;
    high?: number | null;
    low?: number | null;
    ma_200d?: number | null;
  }>;
}

export async function fetchFilteredHistory(
  ticker: string,
  range: "1m" | "6m" | "1y" | "3y" | "5y" | "10y" | "max",
  granularity: "day" | "week" | "month" | "year"
): Promise<FilteredHistoryResponse> {
  const res = await fetch(
    `/api/history/${encodeURIComponent(ticker)}?range=${range}&granularity=${granularity}`,
    { credentials: "same-origin" }
  );
  if (!res.ok) throw new Error(`Failed to fetch history (${res.status})`);
  return res.json();
}

export async function fetchTickerSnapshot(
  ticker: string,
  lang: Language,
  strategyId: string
): Promise<AnalysisReport> {
  const res = await fetch(
    `/api/snapshot/${encodeURIComponent(ticker)}?lang=${lang}&strategy_id=${encodeURIComponent(strategyId)}`
  );
  if (!res.ok) {
    let msg = `Ticker '${ticker}' not found (${res.status})`;
    try {
      const errData = await res.json();
      if (errData?.detail) msg = errData.detail;
    } catch {
      // keep fallback message
    }
    throw new Error(msg);
  }
  return res.json();
}

export interface NewsPointSummary {
  headline: string;
  impact: "POSITIVE" | "NEUTRAL" | "NEGATIVE";
  analysis: string;
}

export interface NewsSummaryResult {
  overall_sentiment: "POSITIVE" | "NEUTRAL" | "NEGATIVE" | "MIXED";
  sentiment_label: string;
  summary: string;
  key_points: NewsPointSummary[];
  investment_advice: string;
  model_used: string;
  latency_ms: number;
}

export async function summarizeRecentNews(params: {
  ticker: string;
  name: string;
  language: Language;
  newsItems: Array<{
    title: string;
    source: string;
    published_at: string;
    snippet?: string | null;
    url?: string;
  }>;
  bypassPasscode?: string;
}): Promise<NewsSummaryResult> {
  const res = await fetch("/api/news/summarize", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ticker: params.ticker,
      name: params.name,
      language: params.language,
      news_items: params.newsItems,
      bypass_passcode: params.bypassPasscode || undefined,
    }),
  });
  if (!res.ok) {
    let msg = `News summary failed (${res.status})`;
    try {
      const errData = await res.json();
      if (errData?.detail) msg = String(errData.detail);
    } catch {
      // keep fallback
    }
    throw new Error(msg);
  }
  return res.json();
}

export async function parseChatFile(
  file: File
): Promise<{ filename: string; text: string; char_count: number }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/chat/parse-file", {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  if (!res.ok) {
    let msg = `Failed to parse ${file.name} (${res.status})`;
    try {
      const errData = await res.json();
      if (errData?.detail) msg = String(errData.detail);
    } catch {
      // keep fallback
    }
    throw new Error(msg);
  }
  return res.json();
}

export interface RagDocument {
  id: string;
  ticker: string;
  filename: string;
  doc_type: string;
  page_count: number;
  chunk_count: number;
  char_count: number;
  created_at?: string | null;
}

export interface RagCitation {
  citation: string;
  filename: string;
  ticker: string;
  page_start: number;
  page_end: number;
  snippet: string;
  rrf_score: number;
}

export async function fetchRagDocuments(ticker?: string): Promise<RagDocument[]> {
  const qs = ticker ? `?ticker=${encodeURIComponent(ticker)}` : "";
  const res = await fetch(`/api/rag/documents${qs}`, { credentials: "same-origin" });
  if (!res.ok) throw new Error(`Failed to load filings (${res.status})`);
  const data = await res.json();
  return Array.isArray(data.documents) ? data.documents : [];
}

export async function uploadRagDocument(
  file: File,
  ticker: string,
  docType = "annual_report"
): Promise<RagDocument> {
  const form = new FormData();
  form.append("file", file);
  form.append("ticker", ticker.trim().toUpperCase());
  form.append("doc_type", docType);
  const res = await fetch("/api/rag/documents", {
    method: "POST",
    credentials: "same-origin",
    body: form,
  });
  if (!res.ok) {
    let msg = `Filing index failed (${res.status})`;
    try {
      const errData = await res.json();
      if (errData?.detail) msg = String(errData.detail);
    } catch {
      // keep fallback
    }
    throw new Error(msg);
  }
  const data = await res.json();
  return data.document;
}

export async function deleteRagDocument(docId: string): Promise<void> {
  const res = await fetch(`/api/rag/documents/${encodeURIComponent(docId)}`, {
    method: "DELETE",
    credentials: "same-origin",
  });
  if (!res.ok) throw new Error(`Delete failed (${res.status})`);
}

export async function sendResearchChat(params: {
  message: string;
  history: ChatMessage[];
  language: Language;
  activeReport?: AnalysisReport | null;
  portfolioSummary?: Record<string, unknown> | null;
  images?: string[];
  fileContexts?: Array<{ filename: string; text: string }>;
  bypassPasscode?: string;
}): Promise<{
  reply: string;
  model_used: string;
  latency_ms: number;
  rag_citations?: RagCitation[];
}> {
  const res = await fetch("/api/chat", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message: params.message,
      history: params.history.map((m) => ({ role: m.role, content: m.content })),
      language: params.language,
      active_report: params.activeReport ?? null,
      portfolio_summary: params.portfolioSummary ?? null,
      images: params.images && params.images.length > 0 ? params.images : undefined,
      file_contexts:
        params.fileContexts && params.fileContexts.length > 0 ? params.fileContexts : undefined,
      bypass_passcode: params.bypassPasscode || undefined,
    }),
  });
  if (!res.ok) {
    let msg = `Chat failed (${res.status})`;
    try {
      const errData = await res.json();
      if (errData?.detail) msg = String(errData.detail);
    } catch {
      const detail = await res.text();
      if (detail) msg = detail;
    }
    throw new Error(msg);
  }
  return res.json();
}

export interface HitlOption {
  key: string;
  label: string;
  description: string;
}

export interface HitlReviewPayload {
  ticker: string;
  name: string;
  asset_type: string;
  current_price: number;
  currency: string;
  composite_score: number;
  valuation_zone: string;
  news_count: number;
  top_headlines: string[];
  options: HitlOption[];
}

export interface StreamHandlers {
  onEvent: (event: string, data: Record<string, unknown>) => void;
  onReportReady: (report: AnalysisReport) => void;
  onHitlInterrupt?: (threadId: string, review: HitlReviewPayload) => void;
  onError: (code: string, message: string) => void;
}

async function _consumeAnalysisSse(res: Response, handlers: StreamHandlers): Promise<void> {
  if (!res.body) {
    handlers.onError("NO_STREAM", "Server returned an empty response stream.");
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const dispatchBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!dataLines.length) return;
    try {
      const parsed = JSON.parse(dataLines.join("\n"));
      handlers.onEvent(eventName, parsed);
      if (eventName === "report_ready" && parsed.report) {
        handlers.onReportReady(parsed.report as AnalysisReport);
      } else if (eventName === "hitl_interrupt" && parsed.thread_id && parsed.review) {
        handlers.onHitlInterrupt?.(String(parsed.thread_id), parsed.review as HitlReviewPayload);
      } else if (eventName === "error") {
        handlers.onError(parsed.code || "ERROR", parsed.message || "Analysis failed.");
      }
    } catch {
      // Ignore partial or malformed SSE chunks
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (part.trim()) dispatchBlock(part);
    }
  }
  if (buffer.trim()) {
    dispatchBlock(buffer);
  }
}

export async function streamLiveAnalysis(
  params: {
    ticker: string;
    strategy: StrategyPlaybook;
    language: Language;
    interactiveMode?: boolean;
    bypassPasscode?: string;
  },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch("/api/analyze/stream", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ticker: params.ticker,
      strategy: params.strategy,
      strategy_id: params.strategy.strategy_id,
      custom_focus: params.strategy.custom_focus,
      language: params.language,
      interactive_mode: Boolean(params.interactiveMode),
      bypass_passcode: params.bypassPasscode || undefined,
    }),
    signal,
  });
  await _consumeAnalysisSse(res, handlers);
}

export async function resumeLiveAnalysis(
  params: {
    threadId: string;
    focusKey: string;
    customNote?: string;
  },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch("/api/analyze/resume", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      thread_id: params.threadId,
      focus_key: params.focusKey,
      custom_note: params.customNote || "",
    }),
    signal,
  });
  await _consumeAnalysisSse(res, handlers);
}

export interface RuntimeSettings {
  brand_en: string;
  brand_zh: string;
  openrouter_configured: boolean;
  llm_primary_model: string;
  llm_fallback_models: string;
  llm_timeout_seconds: number;
  llm_max_concurrency: number;
  news_provider: string;
  tavily_configured?: boolean;
  sec_edgar_enabled?: boolean;
  daily_rate_limit_per_ip: number;
  database_connected: boolean;
  database_detail: string;
}

export async function fetchRuntimeSettings(): Promise<RuntimeSettings> {
  const res = await fetch("/api/settings");
  if (!res.ok) throw new Error(`Failed to fetch settings (${res.status})`);
  return res.json();
}

export async function updateRuntimeSettings(payload: {
  llm_primary_model?: string;
  llm_fallback_models?: string;
  llm_timeout_seconds?: number;
  daily_rate_limit_per_ip?: number;
  news_provider?: "ddg_yf" | "tavily";
  tavily_api_key?: string;
  admin_passcode?: string;
}): Promise<RuntimeSettings> {
  const res = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    let msg = `Failed to save settings (${res.status})`;
    try {
      const errData = await res.json();
      if (errData?.detail) msg = String(errData.detail);
    } catch {
      // keep default error
    }
    throw new Error(msg);
  }
  return res.json();
}

export function exportReportAsMarkdown(report: AnalysisReport): void {
  const lines: string[] = [
    `# InvestGenius (投资天才) Report — ${report.ticker} (${report.name})`,
    "",
    `- **Asset Type**: ${report.asset_type}`,
    `- **Price**: ${report.current_price ?? "N/A"} ${report.currency}`,
    `- **Anti-FOMO Valuation Thermometer**: **${report.valuation_thermometer.score}/100 (${report.valuation_thermometer.zone})**`,
    `- **Strategy**: \`${report.strategy_id}\` | **Generated**: ${report.generated_at}`,
    `- **Guardrail**: ${report.guardrail.passed ? "PASSED" : "WARNING"} (${report.guardrail.matched_numbers_count}/${report.guardrail.checked_numbers_count} numbers verified, ${report.guardrail.retry_count} retries)`,
    "",
    `## Verdict`,
    report.verdict_summary,
    "",
    `## Quality Traffic Lights`,
    ...report.compounder_cards.map(
      (c) => `- **[${c.status}] ${c.title}**: \`${c.value_display}\` — ${c.analogy}`
    ),
    "",
    `## Bull Case`,
    ...report.bull_case.map((b) => `- **${b.title}**: ${b.detail}`),
    "",
    `## Bear Case`,
    ...report.bear_case.map((b) => `- **${b.title}**: ${b.detail}`),
    "",
    `## 90-Day Risk & Catalyst Radar`,
    ...report.risk_radar.map(
      (r) => `- **[${r.severity} | ${r.category}]** [${r.headline}](${r.url}) (${r.source}, ${r.published_at}) — ${r.summary}`
    ),
    "",
    `---`,
    `*${report.disclaimer}*`,
  ];

  const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `InvestGenius_${report.ticker}_${report.language}.md`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
