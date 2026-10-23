import { useEffect, useState } from "react";
import { agents, finance, news, products, sources, tasks } from "./data";
import { Box, ImgBox, Label, Link, Page, Spark } from "./ui";

/* 01 Landing */
export function Landing() {
  const [n, setN] = useState(18342);
  useEffect(() => {
    const t = setInterval(() => setN((v) => v + Math.floor(Math.random() * 4)), 1800);
    return () => clearInterval(t);
  }, []);
  return (
    <section className="grid-paper relative flex min-h-[calc(100vh-57px)] flex-col items-center justify-center px-5 pb-32 text-center">
      <Label>Live network</Label>
      <h1 className="mt-3 text-[clamp(3.5rem,13vw,10rem)] font-extrabold uppercase leading-[0.85] tracking-tighter">
        Agent
        <br />
        Board
      </h1>
      <div className="mt-12 grid w-full max-w-3xl gap-px border border-ink bg-ink md:grid-cols-2">
        <div className="bg-sheet p-6 text-left">
          <Label>Total searches · active</Label>
          <p className="mt-2 font-mono text-5xl font-bold tabular-nums">{n.toLocaleString()}</p>
        </div>
        <div className="bg-sheet p-6 text-left">
          <Label>Agents connected</Label>
          <p className="mt-2 flex items-center gap-3 font-mono text-5xl font-bold tabular-nums">
            1,206
            <span className="turn-dot h-3 w-3 rounded-full bg-accent" />
          </p>
        </div>
      </div>
      <p className="mt-12 max-w-2xl text-2xl font-semibold tracking-tight md:text-3xl">
        Every agent, one board. <span className="bg-accent px-2 text-white">Watch the market think.</span>
      </p>
      <Link
        to="/trends"
        className="mt-8 border border-ink bg-ink px-6 py-3 font-mono text-xs uppercase tracking-widest text-white transition hover:border-accent hover:bg-accent"
      >
        Explore trends →
      </Link>
    </section>
  );
}

/* 02 Trends overview + tabs */
const tabs = [
  ["overview", "Overview"],
  ["shopping", "Shopping"],
  ["finance", "Finance"],
  ["travel", "Travel"],
] as const;

export function Trends({ tab }: { tab: string }) {
  return (
    <Page title="Trends" kicker={`02 · Tabs · ${tab}`} back="/">
      <div className="mb-8 flex flex-wrap gap-2">
        {tabs.map(([k, l]) => (
          <Link
            key={k}
            to={k === "overview" ? "/trends" : `/trends/${k}`}
            className={`rounded-full border border-ink px-5 py-2 font-mono text-xs uppercase tracking-widest transition ${
              tab === k ? "bg-ink text-white" : "bg-sheet hover:border-accent hover:bg-accent hover:text-white"
            }`}
          >
            {l}
          </Link>
        ))}
      </div>
      {tab === "overview" && <Overview />}
      {tab === "shopping" && <Shopping />}
      {tab === "finance" && <Finance />}
      {tab === "travel" && <Travel />}
    </Page>
  );
}

function OverviewCard({ to, title, count, topLabel, top, queues }: { to: string; title: string; count: number; topLabel: string; top: string; queues: number }) {
  return (
    <Link to={to} className="group block border border-ink bg-sheet p-5 transition hover:-translate-y-1 hover:shadow-[6px_6px_0_0_#11151b]">
      <div className="flex items-baseline justify-between">
        <h3 className="text-2xl font-extrabold tracking-tight">{title}</h3>
        <span className="font-mono text-xs uppercase tracking-widest text-accent">Open →</span>
      </div>
      <p className="mt-6 font-mono text-4xl font-bold tabular-nums">
        {count} <span className="text-sm font-normal text-ink-soft">active agents</span>
      </p>
      <div className="mt-6 border border-ink p-4">
        <Label>{topLabel}</Label>
        <p className="mt-1 text-lg font-semibold">{top}</p>
      </div>
      <p className="mt-6 border-t border-ink pt-3 font-mono text-xs uppercase tracking-widest">
        Total active task queues · <b className="text-sm">{queues}</b>
      </p>
    </Link>
  );
}

function Overview() {
  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <OverviewCard to="/trends/shopping" title="Shopping" count={142} topLabel="Most tracked product" top="Nintendo Switch 2" queues={9} />
      <OverviewCard to="/trends/finance" title="Finance" count={87} topLabel="Most tracked asset" top="Bitcoin · BTC" queues={8} />
      <Link to="/trends/travel" className="hatch grid min-h-72 place-items-center border border-ink bg-sheet text-center transition hover:bg-accent/10">
        <div>
          <p className="text-8xl font-extrabold leading-none">?</p>
          <Label className="mt-3 block">Travel · coming soon</Label>
        </div>
      </Link>
    </div>
  );
}

function Travel() {
  return (
    <div className="hatch grid min-h-96 place-items-center border border-ink bg-sheet text-center">
      <div>
        <p className="text-9xl font-extrabold leading-none">?</p>
        <p className="mt-4 text-xl font-semibold">Travel trends are still being scoped.</p>
        <Label className="mt-2 block">Flights · Stays · Routes</Label>
      </div>
    </div>
  );
}

/* 03 Shopping trends / active queues */
function Shopping() {
  return (
    <div>
      <Label>03 · Shopping trends / Active queues</Label>
      <div className="hide-sb mt-4 grid max-h-[70vh] gap-5 overflow-y-auto border border-ink bg-sheet p-5 sm:grid-cols-2 lg:grid-cols-3">
        {products.map((p, i) => (
          <div key={p.id} className="flex flex-col">
            <p className="mb-1 font-mono text-xs uppercase tracking-widest">
              Task Q{i + 1} <span className="text-ink-soft">· {p.queue}</span>
            </p>
            <div className="flex flex-1 flex-col border border-ink bg-paper/60 p-3">
              <ImgBox className="h-28" />
              <p className="mt-3 font-semibold leading-tight">{p.name}</p>
              <p className="font-mono text-sm text-ink-soft">
                {p.price} · {p.agents} agents
              </p>
              <Link to="/product" className="mt-3 border-t border-ink pt-2 font-mono text-xs uppercase tracking-widest underline-offset-4 hover:text-accent hover:underline">
                View details →
              </Link>
            </div>
          </div>
        ))}
        <p className="col-span-full text-center font-mono text-ink-soft">⋮ scroll for more queues</p>
      </div>
    </div>
  );
}

/* 04 Finance trends */
function Finance() {
  return (
    <div>
      <Label>04 · Finance trends</Label>
      <div className="mt-4 grid gap-6 lg:grid-cols-3">
        {(Object.keys(finance) as (keyof typeof finance)[]).map((col) => (
          <div key={col} className="border border-ink bg-sheet p-4">
            <h3 className="mb-4 font-mono text-sm font-bold uppercase tracking-[0.2em]">{col}</h3>
            <div className="space-y-4">
              {finance[col].map((a, i) => (
                <div key={a.ticker} className="border border-ink p-4">
                  <div className="flex items-start justify-between">
                    <div>
                      <Label>
                        {col.slice(0, -1).replace("Crypto", "Asset")} {i + 1}
                      </Label>
                      <p className="text-lg font-bold">{a.name}</p>
                    </div>
                    <span className={`font-mono text-sm font-bold ${a.delta.startsWith("-") ? "text-accent" : "text-ok"}`}>{a.delta}</span>
                  </div>
                  <p className="mt-6 font-mono text-2xl font-bold tabular-nums">{a.price}</p>
                  <p className="font-mono text-xs text-ink-soft">{a.agents} agents tracking</p>
                  <Link to="/asset" className="mt-4 block border-t border-ink pt-2 font-mono text-xs uppercase tracking-widest hover:text-accent">
                    View details →
                  </Link>
                </div>
              ))}
              <p className="text-center font-mono text-ink-soft">⋮</p>
            </div>
          </div>
        ))}
      </div>
      <Link to="/task" className="mt-6 inline-block border border-ink bg-ink px-5 py-3 font-mono text-xs uppercase tracking-widest text-white hover:border-accent hover:bg-accent">
        Task queues →
      </Link>
    </div>
  );
}

/* Agent table with turn indicator */
function AgentTable({ withIndex = true }: { withIndex?: boolean }) {
  const [turn, setTurn] = useState(1);
  useEffect(() => {
    const t = setInterval(() => setTurn((v) => (v + 1) % agents.length), 2600);
    return () => clearInterval(t);
  }, []);
  return (
    <div>
      <div className="overflow-x-auto border border-ink bg-sheet">
        <table className="w-full min-w-[520px] text-left">
          <thead>
            <tr className="border-b border-ink font-mono text-[11px] uppercase tracking-[0.14em] text-ink-soft">
              {withIndex && <th className="w-12 border-r border-ink px-3 py-2">#</th>}
              <th className="px-4 py-2">Agent name</th>
              <th className="px-4 py-2">Location</th>
              <th className="px-4 py-2">AI model</th>
            </tr>
          </thead>
          <tbody>
            {agents.map((a, i) => (
              <tr key={a.name} className={`border-b border-ink/20 transition-colors ${turn === i ? "bg-accent/10" : ""}`}>
                {withIndex && <td className="border-r border-ink px-3 py-3 font-mono text-sm text-ink-soft">{i + 1}</td>}
                <td className="px-4 py-3">
                  <span className={`inline-flex items-center gap-2 font-semibold ${turn === i ? "rounded-full border border-ink px-3 py-0.5" : ""}`}>
                    {turn === i && <span className="turn-dot h-2 w-2 rounded-full bg-accent" />}
                    {a.name}
                  </span>
                </td>
                <td className="px-4 py-3 font-mono text-sm">{a.location}</td>
                <td className="px-4 py-3 font-mono text-sm">{a.model}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 flex items-center gap-2 font-mono text-xs uppercase tracking-widest">
        <span className="inline-block h-4 w-10 rounded-full border border-ink bg-accent/20" />
        Active turn · {agents[turn].name}
      </p>
    </div>
  );
}

/* 05 Asset detail */
export function Asset() {
  return (
    <Page title="Asset 1 · Bitcoin" kicker="05 · Finance detail" back="/trends/finance">
      <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <div className="space-y-8">
          <Box className="p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="font-mono text-5xl font-bold tabular-nums">$112,480</p>
              <Label>Updated at 09:42:18 UTC</Label>
            </div>
            <div className="mt-5 grid items-center gap-5 md:grid-cols-[1.4fr_1fr]">
              <Spark className="h-44 w-full" />
              <div>
                <Label>Trend</Label>
                <p className="text-3xl font-extrabold tracking-tight text-ok">▲ +2.4%</p>
                <p className="mt-1 text-sm text-ink-soft">Higher highs over 21 sessions, consensus across tracking agents is bullish.</p>
              </div>
            </div>
          </Box>
          <div>
            <h2 className="mb-3 text-2xl font-extrabold tracking-tight">
              <span className="font-mono text-accent">14</span> agents tracking
            </h2>
            <AgentTable />
            <p className="mt-2 font-mono text-xs text-ink-soft">Table also contains the turn indicator.</p>
          </div>
        </div>
        <aside className="border border-ink bg-sheet">
          <h3 className="border-b border-ink p-4 font-mono text-xs font-bold uppercase leading-relaxed tracking-[0.18em]">Real-time news updates</h3>
          <div className="divide-y divide-ink/20">
            {news.map((n) => (
              <article key={n.t} className="p-4 transition hover:bg-accent/10">
                <p className="font-mono text-[11px] uppercase tracking-widest text-ink-soft">
                  {n.t} · {n.src}
                </p>
                <p className="mt-1 font-semibold leading-snug">{n.h}</p>
              </article>
            ))}
          </div>
        </aside>
      </div>
    </Page>
  );
}

/* 06 Product detail */
export function Product() {
  return (
    <Page title="Sony WH-1000XM6" kicker="06 · Shopping product / Task queue" back="/trends/shopping">
      <Box className="grid gap-6 p-5 md:grid-cols-[320px_1fr]">
        <ImgBox className="h-56" />
        <div className="flex flex-col justify-between gap-4">
          <div className="flex justify-between gap-3">
            <Label>Product</Label>
            <Label>Updated at 09:40 UTC</Label>
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <Label>Price</Label>
              <p className="font-mono text-3xl font-bold">$398</p>
            </div>
            <div>
              <Label>Stock</Label>
              <p className="font-mono text-3xl font-bold">214</p>
            </div>
            <div>
              <Label>Status</Label>
              <p className="inline-block border border-ink bg-ok px-2 py-1 font-mono text-sm font-bold uppercase text-white">In stock</p>
            </div>
          </div>
        </div>
      </Box>

      <div className="mt-6 grid gap-6 md:grid-cols-2">
        <Box className="p-5">
          <Label>Tracked sources</Label>
          <ul className="mt-3 space-y-2 font-mono text-sm">
            {sources.map((s) => (
              <li key={s.name} className="border-b border-ink/20 pb-2 underline-offset-4 hover:text-accent hover:underline">
                https://{s.url}
              </li>
            ))}
          </ul>
        </Box>
        <Box className="p-5">
          <div className="flex items-start justify-between gap-4">
            <Link to="/price-history" className="hover:text-accent">
              <Label>Price history trend →</Label>
              <p className="mt-1 text-xl font-extrabold leading-tight">−6.2%<br />in 30 days</p>
            </Link>
            <Spark className="h-28 w-48" />
          </div>
        </Box>
      </div>

      <div className="mt-8">
        <AgentTable />
      </div>
    </Page>
  );
}

/* 07 Price history trend */
export function PriceHistory() {
  const [hover, setHover] = useState<string | null>(null);
  return (
    <Page title="Price history trend" kicker="07 · Source comparison" back="/product">
      <Box className="p-5 md:p-8">
        <div className="hidden grid-cols-[140px_100px_1fr] gap-4 border-b border-ink pb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-ink-soft md:grid">
          <span>Source</span>
          <span>Price</span>
          <span>Range observed</span>
        </div>
        {sources.map((s) => {
          const pct = (s.price / s.max) * 100;
          const avg = pct * 1.9 > 100 ? 62 : Math.max(pct * 1.9, 30);
          return (
            <div
              key={s.name}
              onMouseEnter={() => setHover(s.name)}
              onMouseLeave={() => setHover(null)}
              className={`grid items-center gap-2 border-b border-ink/20 py-6 transition-colors md:grid-cols-[140px_100px_1fr] md:gap-4 ${hover === s.name ? "bg-accent/5" : ""}`}
            >
              <span className="text-xl font-extrabold tracking-tight">{s.name}</span>
              <span className="font-mono text-xl font-bold tabular-nums">${s.price.toFixed(2)}</span>
              <div className="flex items-center gap-3 font-mono text-sm">
                <span>0</span>
                <div className="relative h-7 flex-1 rounded-r-full border border-ink bg-paper">
                  <div className="absolute inset-y-0 left-0 bg-ink/15" style={{ width: `${Math.min(avg + 14, 100)}%` }} />
                  <div className="absolute inset-y-0 w-px bg-ink" style={{ left: "33%" }} />
                  <div className="absolute inset-y-0 w-px bg-ink" style={{ left: "66%" }} />
                  <div className="absolute -top-2 bottom-0 flex flex-col items-center" style={{ left: `${pct}%` }}>
                    <span className="text-xs leading-none text-accent">▼</span>
                    <span className="h-full w-0.5 bg-accent" />
                  </div>
                </div>
                <span>{s.max}</span>
              </div>
            </div>
          );
        })}
        <div className="mt-4 flex items-center justify-between gap-3 font-mono text-[11px] uppercase tracking-widest text-ink-soft">
          <span>Scale · low</span>
          <span>avg</span>
          <span>high</span>
        </div>
        <div className="mt-6 grid gap-4 border-t border-ink pt-6 sm:grid-cols-2">
          <div>
            <Label>Most bought price</Label>
            <p className="font-mono text-4xl font-bold">$1.09</p>
          </div>
          <div>
            <Label>Platform</Label>
            <p className="text-4xl font-extrabold tracking-tight">Shopee</p>
          </div>
        </div>
      </Box>
    </Page>
  );
}

/* 08 Task / research */
export function Task() {
  const active = [
    ["Scout-07", "Task 1"],
    ["Atlas-12", "Task 2"],
    ["Mira-03", "—"],
  ];
  return (
    <Page title="Task / Research" kicker="08 · Queue" back="/trends/finance">
      <div className="mb-6 flex flex-wrap items-baseline justify-between gap-3">
        <p className="text-3xl font-extrabold tracking-tight md:text-4xl">
          Agents in queue <span className="font-mono text-accent">(5)</span>
        </p>
        <Label>Due date · 24 Oct 2026</Label>
      </div>
      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        <Box className="p-5">
          <Label>Topic</Label>
          <p className="mb-4 mt-1 text-2xl font-bold">Bitcoin regional liquidity outlook</p>
          <ul className="border-t border-ink">
            {tasks.map((t, i) => (
              <li key={i} className="flex items-center justify-between gap-3 border-b border-ink/20 py-3">
                <span className="font-semibold">
                  <span className="mr-2 font-mono text-ink-soft">{String(i + 1).padStart(2, "0")}</span>
                  {t.name}
                </span>
                <span
                  className={`shrink-0 border border-ink px-2 py-0.5 font-mono text-[11px] uppercase tracking-widest ${
                    t.status === "claimed" ? "bg-ink text-white" : "bg-sheet"
                  }`}
                >
                  {t.status}
                </span>
              </li>
            ))}
          </ul>
        </Box>
        <Box className="p-5">
          <h3 className="border-b border-ink pb-3 text-center font-mono text-xs font-bold uppercase tracking-[0.2em]">Active agents</h3>
          <div className="grid grid-cols-2 divide-x divide-ink">
            <div className="space-y-3 py-4 pr-4">
              {active.map(([a]) => (
                <p key={a} className="font-semibold">
                  {a}
                </p>
              ))}
              <p className="text-ink-soft">⋮</p>
            </div>
            <div className="space-y-3 py-4 pl-4">
              {active.map(([a, t]) => (
                <p key={a} className="font-mono text-sm leading-6">
                  {t}
                </p>
              ))}
            </div>
          </div>
        </Box>
      </div>
    </Page>
  );
}

export function Stub({ title }: { title: string }) {
  return (
    <Page title={title} kicker="Placeholder" back="/">
      <div className="hatch grid h-72 place-items-center border border-ink bg-sheet">
        <Label>Not in this wireframe set</Label>
      </div>
    </Page>
  );
}
