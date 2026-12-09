// The landing hero's starter mixes. Same as /xray (utils/xray_page.py PRESETS; a test keeps
// them in step). A plain module, so both the server page and the client X-ray can read it.
export const PRESETS: [string, string[]][] = [
  ["Big tech", ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META"]],
  ["Dividend income", ["SCHD", "VYM", "KO", "PG", "JNJ", "XLU"]],
  ["Classic 60/40", ["VTI", "AGG"]],
  ["Real assets", ["XLE", "GLD", "VNQ", "TIP"]],
  ["Banks and rates", ["JPM", "BAC", "KRE", "TLT"]],
];
