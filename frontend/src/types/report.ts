export type Language = "en" | "zh";
export type AssetType = "EQUITY" | "ETF";
export type ThermometerZone = "COOL" | "FAIR" | "HOT";
export type TrafficLightStatus = "GREEN" | "YELLOW" | "RED" | "NA";
export type RiskSeverity = "LOW" | "MEDIUM" | "HIGH";

export interface LocalizedText {
  en: string;
  zh: string;
}

export interface QuantRules {
  max_valuation_temp: number;
  min_roe_pct: number;
  require_positive_fcf: boolean;
  min_revenue_growth_pct: number;
  max_debt_to_equity: number;
  max_fair_pe: number;
}

export interface StrategyPlaybook {
  strategy_id: string;
  name: LocalizedText;
  description: LocalizedText;
  quant_rules: QuantRules;
  qualitative_checks: string[];
  custom_focus: string;
}

export interface CurrencyAudit {
  trading_currency: string;
  reporting_currency: string;
  fx_rate_applied: number;
  normalized: boolean;
  note: string;
}

export interface ThermometerBreakdownItem {
  component: string;
  weight_original: number;
  weight_effective: number;
  sub_score: number | null;
  detail: string;
}

export type QuadrantCode =
  | "GOLDEN_ZONE"
  | "QUALITY_EXPENSIVE"
  | "VALUE_CASH_COW"
  | "VALUE_TRAP"
  | "LOW_CONFIDENCE"
  | "BALANCED";

export interface ValuationThermometer {
  score: number;
  zone: ThermometerZone;
  asset_type: AssetType;
  breakdown: ThermometerBreakdownItem[];
  missing_components: string[];
  valuation_safety_score?: number | null;
  quality_score?: number | null;
  composite_score?: number | null;
  data_completeness_pct?: number;
  confidence_level?: "HIGH" | "MEDIUM" | "LOW";
  quadrant?: QuadrantCode;
  value_trap_warning?: string | null;
}

export interface TopHolding {
  symbol: string;
  name: string;
  weight_pct: number | null;
}

export interface EquityFundamentals {
  ticker: string;
  name: string;
  asset_type: "EQUITY";
  current_price: number | null;
  currency: string;
  market_cap: number | null;
  high_3y: number | null;
  low_3y: number | null;
  price_position_3y_pct: number | null;
  ma_200d: number | null;
  distance_from_200d_ma_pct: number | null;
  trailing_pe: number | null;
  trailing_pe_status: "NORMAL" | "NEGATIVE_OR_DISTORTED" | "MISSING";
  trailing_pe_note: string | null;
  forward_pe: number | null;
  price_to_sales: number | null;
  roe_pct: number | null;
  free_cash_flow: number | null;
  fcf_yield_pct: number | null;
  revenue_growth_yoy_pct: number | null;
  net_income_growth_yoy_pct: number | null;
  debt_to_equity: number | null;
  total_cash: number | null;
  total_debt: number | null;
  cash_to_debt: number | null;
  dividend_yield_pct: number | null;
  analyst_target_mean: number | null;
  analyst_upside_pct: number | null;
  currency_audit: CurrencyAudit;
  valuation_thermometer: ValuationThermometer;
  missing_fields: Record<string, string>;
}

export interface EtfFundamentals {
  ticker: string;
  name: string;
  asset_type: "ETF";
  current_price: number | null;
  currency: string;
  high_3y: number | null;
  low_3y: number | null;
  price_position_3y_pct: number | null;
  ma_200d: number | null;
  distance_from_200d_ma_pct: number | null;
  drawdown_from_3y_high_pct: number | null;
  expense_ratio_pct: number | null;
  dividend_yield_pct: number | null;
  cagr_3y_pct: number | null;
  max_drawdown_3y_pct: number | null;
  top_holdings: TopHolding[];
  top_10_weight_pct: number | null;
  concentration_note: string | null;
  valuation_thermometer: ValuationThermometer;
  missing_fields: Record<string, string>;
}

export interface PricePoint {
  date: string;
  close: number;
  ma_200d: number | null;
}

export interface NewsItem {
  title: string;
  source: string;
  published_at: string;
  url: string;
  snippet: string;
  provider: string;
}

export interface CompounderCard {
  key: string;
  title: string;
  value_display: string;
  status: TrafficLightStatus;
  analogy: string;
}

export interface DebatePoint {
  title: string;
  detail: string;
}

export interface RiskEvent {
  category: "Regulatory" | "Earnings/Guidance" | "Competition/Insider" | "Macro/Other";
  severity: RiskSeverity;
  headline: string;
  summary: string;
  source: string;
  published_at: string;
  url: string;
}

export interface GuardrailMismatch {
  claimed_value: string;
  context: string;
  reason: string;
}

export interface GuardrailResult {
  passed: boolean;
  checked_numbers_count: number;
  matched_numbers_count: number;
  mismatches: GuardrailMismatch[];
  invalid_urls: string[];
  retry_count: number;
  warning: string | null;
}

export interface TraceEvent {
  node: string;
  action: string;
  summary: string;
  latency_ms: number;
  model_used: string | null;
  prompt_tokens: number;
  completion_tokens: number;
}

export interface AnalysisReport {
  report_id: string | null;
  ticker: string;
  name: string;
  asset_type: AssetType;
  language: Language;
  strategy_id: string;
  generated_at: string;
  current_price: number | null;
  currency: string;
  valuation_thermometer: ValuationThermometer;
  verdict_summary: string;
  compounder_cards: CompounderCard[];
  price_history: PricePoint[];
  bull_case: DebatePoint[];
  bear_case: DebatePoint[];
  cross_verification_notes: string[];
  risk_radar: RiskEvent[];
  currency_audit: CurrencyAudit | null;
  fundamentals: EquityFundamentals | EtfFundamentals;
  news_items: NewsItem[];
  guardrail: GuardrailResult;
  trace: TraceEvent[];
  disclaimer: string;
}

export interface StreamProgressItem {
  event: string;
  node?: string;
  message: string;
  timestamp: string;
}

export type ViewMode = "lite" | "pro" | "dashboard";

export interface SearchResultItem {
  symbol: string;
  name: string;
  exchange: string;
  asset_type: AssetType;
}

export interface QuoteItem {
  ticker: string;
  name: string;
  price: number | null;
  prev_close: number | null;
  change: number | null;
  change_pct: number | null;
  currency: string;
}

export interface WatchlistEntry {
  ticker: string;
  name: string;
  asset_type: AssetType;
}

export interface PortfolioPosition {
  ticker: string;
  name: string;
  shares: number;
  avgCost: number;
  currency: string;
  category?: "US" | "HK" | "FUND";
  manualPrice?: number;
  manualDayPnl?: number;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  model_used?: string;
  latency_ms?: number;
}
