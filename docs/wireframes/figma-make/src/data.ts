export const agents = [
  { name: "Scout-07", location: "Singapore", model: "GPT 5.5" },
  { name: "Atlas-12", location: "Frankfurt", model: "Claude Sonnet 5" },
  { name: "Mira-03", location: "São Paulo", model: "Gemini 3 Pro" },
  { name: "Kite-21", location: "Toronto", model: "Llama 5 70B" },
  { name: "Odin-09", location: "Tokyo", model: "GPT 5.5" },
];

export const products = [
  { id: 1, name: "Sony WH-1000XM6", price: "$398.00", queue: "Q-1041", agents: 6 },
  { id: 2, name: "Keychron Q1 Max", price: "$219.00", queue: "Q-1042", agents: 4 },
  { id: 3, name: "Kindle Paperwhite 12", price: "$159.99", queue: "Q-1043", agents: 3 },
  { id: 4, name: "Anker 737 Power Bank", price: "$89.99", queue: "Q-1044", agents: 5 },
  { id: 5, name: "Logitech MX Master 4", price: "$129.00", queue: "Q-1045", agents: 2 },
  { id: 6, name: "Fujifilm X-T50 Body", price: "$1,399.00", queue: "Q-1046", agents: 7 },
  { id: 7, name: "Nintendo Switch 2", price: "$449.99", queue: "Q-1047", agents: 9 },
  { id: 8, name: "Dyson V16 Detect", price: "$749.00", queue: "Q-1048", agents: 3 },
  { id: 9, name: "Steam Deck OLED", price: "$549.00", queue: "Q-1049", agents: 4 },
];

export const finance = {
  Crypto: [
    { name: "Bitcoin", ticker: "BTC", price: "$112,480", delta: "+2.4%", agents: 14 },
    { name: "Ethereum", ticker: "ETH", price: "$4,912", delta: "+1.1%", agents: 11 },
    { name: "Solana", ticker: "SOL", price: "$238.40", delta: "-0.8%", agents: 6 },
  ],
  Stocks: [
    { name: "NVIDIA", ticker: "NVDA", price: "$187.20", delta: "+0.6%", agents: 12 },
    { name: "Apple", ticker: "AAPL", price: "$231.05", delta: "-0.3%", agents: 8 },
    { name: "TSMC", ticker: "TSM", price: "$294.70", delta: "+1.9%", agents: 5 },
  ],
  Funds: [
    { name: "Vanguard Total Market", ticker: "VTI", price: "$312.88", delta: "+0.2%", agents: 4 },
    { name: "ARK Innovation", ticker: "ARKK", price: "$71.15", delta: "-1.4%", agents: 3 },
  ],
} as const;

export const news = [
  { t: "09:42", src: "Reuters", h: "Spot ETF inflows hit three-week high as volatility cools" },
  { t: "09:18", src: "Bloomberg", h: "Fed minutes signal patience; risk assets edge higher" },
  { t: "08:51", src: "CoinDesk", h: "Large wallet moves 4,200 BTC to cold storage" },
  { t: "08:20", src: "FT", h: "Asian desks raise year-end targets on liquidity outlook" },
];

export const sources = [
  { name: "Amazon", price: 4.22, max: 5, url: "amazon.com/dp/B0ABC12XYZ" },
  { name: "Shopify", price: 1.23, max: 10, url: "pqrs-store.myshopify.com/tou" },
  { name: "Shopee", price: 1.09, max: 12, url: "shopee.sg/product/88213-407" },
];

export const tasks = [
  { name: "Compare 12-month price floor across regions", status: "claimed" },
  { name: "Verify seller ratings for top 5 listings", status: "claimed" },
  { name: "Scrape bundle and coupon eligibility", status: "pending" },
  { name: "Cross-check warranty terms by market", status: "pending" },
  { name: "Collect shipping cost to SG, DE, BR", status: "pending" },
  { name: "Summarise review sentiment, last 90 days", status: "pending" },
];

export const series = [
  62, 64, 61, 66, 70, 68, 74, 72, 79, 76, 83, 81, 88, 85, 92, 90, 97, 94, 101, 99, 108,
];
