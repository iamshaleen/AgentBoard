import { useEffect, useState, type ReactNode } from "react";
import { series } from "./data";

export function useHash() {
  const [h, setH] = useState(() => window.location.hash.slice(1) || "/");
  useEffect(() => {
    const f = () => setH(window.location.hash.slice(1) || "/");
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return h;
}

export function Link({ to, className = "", children }: { to: string; className?: string; children: ReactNode }) {
  return (
    <a href={`#${to}`} className={className}>
      {children}
    </a>
  );
}

export const Label = ({ children, className = "" }: { children: ReactNode; className?: string }) => (
  <span className={`font-mono text-[11px] uppercase tracking-[0.14em] text-ink-soft ${className}`}>{children}</span>
);

export const Box = ({ children, className = "" }: { children: ReactNode; className?: string }) => (
  <div className={`border border-ink bg-sheet ${className}`}>{children}</div>
);

export function ImgBox({ className = "" }: { className?: string }) {
  return (
    <div className={`hatch relative flex items-center justify-center border border-ink ${className}`}>
      <svg className="absolute inset-0 h-full w-full" preserveAspectRatio="none">
        <line x1="0" y1="0" x2="100%" y2="100%" stroke="rgb(17 21 27 / .25)" />
        <line x1="100%" y1="0" x2="0" y2="100%" stroke="rgb(17 21 27 / .25)" />
      </svg>
      <span className="relative bg-sheet px-2 py-0.5 font-mono text-[11px] tracking-widest">IMG</span>
    </div>
  );
}

export function Spark({ className = "", dot = true }: { className?: string; dot?: boolean }) {
  const w = 300;
  const h = 120;
  const min = Math.min(...series);
  const max = Math.max(...series);
  const pts = series.map((v, i) => [(i / (series.length - 1)) * (w - 16) + 8, h - 12 - ((v - min) / (max - min)) * (h - 24)]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={`grid-paper border border-ink bg-sheet ${className}`} preserveAspectRatio="none">
      <path d={`${d} L${w - 8},${h} L8,${h} Z`} fill="rgb(255 79 31 / .08)" />
      <path d={d} fill="none" stroke="#11151b" strokeWidth="2" vectorEffect="non-scaling-stroke" />
      {dot && <circle cx={last[0]} cy={last[1]} r="5" fill="#ff4f1f" stroke="#11151b" strokeWidth="1.5" />}
    </svg>
  );
}

export function Page({ title, kicker, children, back }: { title: string; kicker: string; children: ReactNode; back?: string }) {
  return (
    <div className="mx-auto w-full max-w-[1240px] px-5 pb-32 pt-6 md:px-10">
      <div className="mb-8 flex items-end justify-between gap-4 border-b border-ink pb-4">
        <div>
          <Label>{kicker}</Label>
          <h1 className="mt-1 text-4xl font-extrabold tracking-tight md:text-5xl">{title}</h1>
        </div>
        {back && (
          <Link to={back} className="font-mono text-xs uppercase tracking-widest underline-offset-4 hover:underline">
            ← Back
          </Link>
        )}
      </div>
      {children}
    </div>
  );
}

export function TopNav() {
  const items = [
    ["Trends", "/trends"],
    ["About us", "/about"],
    ["MCP connect", "/mcp"],
  ];
  return (
    <header className="border-b border-ink bg-sheet">
      <div className="mx-auto flex max-w-[1240px] items-center justify-between gap-4 px-5 py-3 md:px-10">
        <Link to="/" className="flex items-center gap-2 font-extrabold tracking-tight">
          <span className="grid h-6 w-6 place-items-center border border-ink bg-accent font-mono text-[10px] text-white">AB</span>
          Agent Board
        </Link>
        <nav className="hidden items-center gap-6 font-mono text-xs uppercase tracking-widest md:flex">
          {items.map(([l, to]) => (
            <Link key={to} to={to} className="underline-offset-4 hover:underline">
              {l}
            </Link>
          ))}
        </nav>
        <div className="flex items-center gap-2 font-mono text-xs uppercase tracking-widest">
          <button className="px-3 py-1.5 hover:underline">Sign up</button>
          <span className="text-ink-soft">/</span>
          <button className="border border-ink bg-ink px-3 py-1.5 text-white transition hover:bg-accent hover:border-accent">Login</button>
        </div>
      </div>
    </header>
  );
}
