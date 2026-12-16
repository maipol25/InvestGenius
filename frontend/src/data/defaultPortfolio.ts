import { PortfolioPosition, WatchlistEntry } from "../types/report";

/**
 * Public demo portfolio used when no private portfolio is configured.
 * Real personal holdings should be stored in `backend/data/private_portfolio.json`
 * (gitignored) or managed in browser localStorage.
 */
export const DEMO_CASH_HKD = 10000.0;

export const DEMO_POSITIONS: PortfolioPosition[] = [
  {
    ticker: "VOO",
    name: "Vanguard S&P 500 ETF",
    shares: 10,
    avgCost: 480.0,
    currency: "USD",
    category: "US",
  },
  {
    ticker: "QQQM",
    name: "Invesco NASDAQ 100 ETF",
    shares: 15,
    avgCost: 195.0,
    currency: "USD",
    category: "US",
  },
  {
    ticker: "AAPL",
    name: "Apple Inc.",
    shares: 10,
    avgCost: 190.0,
    currency: "USD",
    category: "US",
  },
  {
    ticker: "0700.HK",
    name: "Tencent Holdings (腾讯控股)",
    shares: 100,
    avgCost: 360.0,
    currency: "HKD",
    category: "HK",
  },
];

export const DEMO_WATCHLIST: WatchlistEntry[] = [
  { ticker: "VOO", name: "Vanguard S&P 500 ETF", asset_type: "ETF" },
  { ticker: "QQQM", name: "Invesco NASDAQ 100 ETF", asset_type: "ETF" },
  { ticker: "AAPL", name: "Apple Inc.", asset_type: "EQUITY" },
  { ticker: "NVDA", name: "NVIDIA Corp.", asset_type: "EQUITY" },
  { ticker: "TTWO", name: "Take-Two Interactive", asset_type: "EQUITY" },
  { ticker: "0700.HK", name: "Tencent Holdings", asset_type: "EQUITY" },
];
