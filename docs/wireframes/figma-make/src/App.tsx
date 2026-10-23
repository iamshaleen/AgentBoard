import { Asset, Landing, PriceHistory, Product, Stub, Task, Trends } from "./pages";
import { Link, TopNav, useHash } from "./ui";

const screens: [string, string, string][] = [
  ["01", "Landing", "/"],
  ["02", "Trends", "/trends"],
  ["03", "Shopping", "/trends/shopping"],
  ["04", "Finance", "/trends/finance"],
  ["05", "Asset", "/asset"],
  ["06", "Product", "/product"],
  ["07", "Price history", "/price-history"],
  ["08", "Task", "/task"],
];

export default function App() {
  const path = useHash();
  let view;
  if (path === "/") view = <Landing />;
  else if (path.startsWith("/trends")) view = <Trends tab={path.split("/")[2] ?? "overview"} />;
  else if (path === "/asset") view = <Asset />;
  else if (path === "/product") view = <Product />;
  else if (path === "/price-history") view = <PriceHistory />;
  else if (path === "/task") view = <Task />;
  else if (path === "/about") view = <Stub title="About us" />;
  else if (path === "/mcp") view = <Stub title="MCP connect" />;
  else view = <Landing />;

  return (
    <div className="min-h-screen">
      <TopNav />
      {view}
      <nav className="fixed inset-x-0 bottom-3 z-10 flex justify-center px-3">
        <div className="hide-sb flex max-w-full gap-px overflow-x-auto border border-ink bg-ink shadow-[4px_4px_0_0_#11151b]">
          {screens.map(([n, l, to]) => {
            const on = path === to;
            return (
              <Link
                key={n}
                to={to}
                className={`flex shrink-0 items-center gap-2 px-3 py-2 font-mono text-[11px] uppercase tracking-widest transition ${
                  on ? "bg-accent text-white" : "bg-sheet hover:bg-paper"
                }`}
              >
                <b>{n}</b>
                <span className="hidden sm:inline">{l}</span>
              </Link>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
