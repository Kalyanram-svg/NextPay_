import {
  AlertTriangle, BarChart3, Bell, Bookmark, BrainCircuit, FileText, FlaskConical, Gauge, LayoutDashboard,
  Menu, Moon, PieChart, Scale, Search, ShieldHalf, Sun, Upload, Users, X,
} from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import NextPayLogo from "../components/NextPayLogo";
import { useTheme } from "../context/ThemeContext";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import api from "../services/api";
import { dateTime } from "../utils/format";

// Grouped so the sidebar stays scannable. Per-customer financial analysis lives on the customer page.
export const NAV_GROUPS = [
  { title: "Dashboard", items: [{ to: "/", label: "Overview", icon: LayoutDashboard, end: true }] },
  { title: "Customers", items: [
    { to: "/customers", label: "Customers", icon: Users },
    { to: "/disputes", label: "Dispute Tracker", icon: Scale },
    { to: "/watchlist", label: "Watchlist", icon: Bookmark },
    { to: "/risk-assessment", label: "Risk Assessment", icon: Gauge },
    { to: "/what-if", label: "What-if Simulator", icon: FlaskConical },
  ] },
  { title: "Financial Analytics", items: [
    { to: "/portfolio-insights", label: "Portfolio Insights", icon: PieChart },
    { to: "/anomaly-monitor", label: "Anomaly Monitor", icon: AlertTriangle },
    { to: "/analytics", label: "Analytics", icon: BarChart3 },
    { to: "/model-insights", label: "Model Insights", icon: BrainCircuit },
  ] },
  { title: "Data & Reports", items: [
    { to: "/bulk-prediction", label: "Bulk Prediction", icon: Upload },
    { to: "/reports", label: "Reports", icon: FileText },
  ] },
];
export const NAV = NAV_GROUPS.flatMap((g) => g.items);
// Shown only to Admins; the backend enforces the role on every /api/admin endpoint.
export const ADMIN_NAV = { to: "/administration", label: "Administration", icon: ShieldHalf };

const NOTIFY_TYPES = ["PREDICTION_CREATED", "BULK_UPLOAD", "REPORT_GENERATED", "THRESHOLD_CHANGED", "SETTINGS_UPDATED", "RECORD_DELETED", "WATCHLIST_ADDED", "DISPUTE_RAISED", "DISPUTE_STATUS_UPDATED"];
const describe = (n) => {
  const m = n.metadata || {};
  switch (n.activity_type) {
    case "PREDICTION_CREATED":
      return { text: `Prediction ${n.reference_id}: ${m.risk} risk`, to: m.prediction_id ? `/customers/${m.prediction_id}` : "/customers" };
    case "BULK_UPLOAD":
      return { text: `Bulk upload "${m.file_name}" ${m.status} (${m.valid}/${m.total} valid)`, to: `/bulk-prediction?upload=${n.reference_id}` };
    case "REPORT_GENERATED":
      return { text: `PDF report generated for ${n.reference_id}`, to: "/reports" };
    case "THRESHOLD_CHANGED":
      return { text: `Decision threshold changed to ${m.new}`, to: "/" };
    case "SETTINGS_UPDATED":
      return { text: "Risk bands updated", to: "/" };
    case "WATCHLIST_ADDED":
      return { text: `${n.reference_id} added to your watchlist`, to: "/watchlist" };
    case "RECORD_DELETED":
      return { text: `Record ${n.reference_id} deleted`, to: "/customers" };
    case "DISPUTE_RAISED":
      return { text: `Dispute ${n.reference_id} raised for ${m.customer_reference || ""}`, to: "/disputes" };
    case "DISPUTE_STATUS_UPDATED":
      return { text: `Dispute ${n.reference_id} moved to ${m.new_status}`, to: "/disputes" };
    default:
      return { text: n.activity_type, to: "/" };
  }
};

function Sidebar({ onNavigate }) {
  const { user } = useAuth();
  const groups = user?.role === "ADMIN" ? [...NAV_GROUPS, { title: "Admin", items: [ADMIN_NAV] }] : NAV_GROUPS;
  return (
    <div className="flex h-full flex-col">
      <Link to="/" onClick={onNavigate} className="flex h-16 items-center gap-2.5 border-b border-line px-5" aria-label="NextPay home">
        <NextPayLogo className="h-8 w-8" />
        <span className="text-[16px] font-semibold tracking-tight">NextPay</span>
      </Link>
      <nav className="flex-1 overflow-y-auto p-3" aria-label="Main navigation">
        {groups.map((g) => (
          <div key={g.title} className="mb-3 last:mb-0">
            <p className="px-3 pb-1 pt-1 text-[11px] font-semibold uppercase tracking-wide text-muted/80">{g.title}</p>
            <div className="space-y-0.5">
              {g.items.map(({ to, label, icon: Icon, end }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={end}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    `flex items-center gap-3 rounded-[10px] px-3 py-2 text-sm font-medium transition-colors ${
                      isActive ? "bg-primary-soft text-primary" : "text-muted hover:bg-canvas hover:text-ink"
                    }`
                  }
                >
                  <Icon className="h-[18px] w-[18px]" />
                  {label}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>
      <p className="border-t border-line px-5 py-3 text-[11px] text-muted">NextPay · B.Tech CSE ML Project · v2.0.0</p>
    </div>
  );
}

export function ThemeToggle() {
  const { theme, toggleTheme } = useTheme();
  const dark = theme === "dark";
  return (
    <button
      onClick={toggleTheme}
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      title={dark ? "Light mode" : "Dark mode"}
      className="rounded-[10px] p-2 text-muted transition-colors hover:bg-canvas hover:text-ink"
    >
      {dark ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
    </button>
  );
}

function Notifications() {
  const { user } = useAuth();
  // Seen-state is stored per account, so one user's actions never affect another user on the same browser.
  const seenKey = `cs_notif_seen_${user?.id ?? "anon"}`;
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState([]);
  const [lastSeen, setLastSeen] = useState(() => localStorage.getItem(seenKey) || "");
  useEffect(() => setLastSeen(localStorage.getItem(seenKey) || ""), [seenKey]);
  const ref = useRef(null);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    api.get("/audit-logs", { params: { page_size: 30 } })
      .then((r) => setItems(r.data.items.filter((i) => NOTIFY_TYPES.includes(i.activity_type)).slice(0, 8)))
      .catch(() => {});
  }, [location.pathname]);

  useEffect(() => {
    const close = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const unread = items.filter((i) => !lastSeen || i.created_at > lastSeen).length;
  const toggle = () => {
    setOpen((o) => !o);
    if (!open && items[0]) {
      localStorage.setItem(seenKey, items[0].created_at);
      setTimeout(() => setLastSeen(items[0].created_at), 1500);
    }
  };

  return (
    <div className="relative" ref={ref}>
      <button onClick={toggle} aria-label="Notifications" className="relative rounded-[10px] p-2 text-muted hover:bg-canvas hover:text-ink">
        <Bell className="h-5 w-5" />
        {unread > 0 && (
          <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-risk-high px-1 text-[10px] font-semibold text-white">{unread}</span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-80 rounded-[12px] border border-line bg-card shadow-lg">
          <div className="border-b border-line px-4 py-3 text-sm font-semibold">Recent activity</div>
          {items.length === 0 ? (
            <p className="px-4 py-6 text-center text-[13px] text-muted">No activity yet.</p>
          ) : (
            <ul className="max-h-80 overflow-y-auto">
              {items.map((n) => {
                const d = describe(n);
                const isNew = !lastSeen || n.created_at > lastSeen;
                return (
                  <li key={n.id}>
                    <button
                      onClick={() => { setOpen(false); navigate(d.to); }}
                      className="flex w-full items-start gap-2 px-4 py-2.5 text-left hover:bg-canvas"
                    >
                      <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${isNew ? "bg-primary" : "bg-transparent"}`} />
                      <span>
                        <span className="block text-[13px] text-ink">{d.text}</span>
                        <span className="text-[11px] text-muted">{dateTime(n.created_at)}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export default function AppLayout() {
  const { theme } = useTheme();
  // The dark class is applied only while the app shell is mounted.
  useLayoutEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    return () => document.documentElement.classList.remove("dark");
  }, [theme]);
  const [drawer, setDrawer] = useState(false);
  const [query, setQuery] = useState("");
  const location = useLocation();
  const navigate = useNavigate();
  const current = [...NAV, ADMIN_NAV].find((n) => (n.end ? location.pathname === n.to : location.pathname.startsWith(n.to))) || NAV[0];

  const search = (e) => {
    e.preventDefault();
    navigate(`/customers?search=${encodeURIComponent(query.trim())}`);
  };

  return (
    <div className="flex h-full">
      <aside className="hidden w-60 shrink-0 border-r border-line bg-sidebar lg:block">
        <Sidebar />
      </aside>
      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-overlay" onClick={() => setDrawer(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 bg-sidebar shadow-xl">
            <button onClick={() => setDrawer(false)} aria-label="Close menu" className="absolute right-3 top-4 rounded p-1 text-muted">
              <X className="h-5 w-5" />
            </button>
            <Sidebar onNavigate={() => setDrawer(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-line bg-card/95 px-4 backdrop-blur sm:px-6">
          <button className="rounded-[10px] p-2 text-muted hover:bg-canvas lg:hidden" onClick={() => setDrawer(true)} aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </button>
          <h2 className="hidden text-[15px] font-semibold sm:block">{current.label}</h2>
          <form onSubmit={search} className="ml-auto flex w-full max-w-xs items-center" role="search">
            <div className="relative w-full">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search customer reference…"
                aria-label="Search customers"
                className="h-9 w-full rounded-[10px] border border-line bg-canvas pl-9 pr-3 text-sm focus:border-primary focus:bg-card focus:outline-none"
              />
            </div>
          </form>
          <ThemeToggle />
          <Notifications />
          <div className="flex items-center gap-2 rounded-[10px] p-1 pr-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-primary-soft text-xs font-semibold text-primary">NP</span>
            <span className="hidden text-left md:block">
              <span className="block text-[13px] font-medium leading-tight">NextPay</span>
              <span className="block text-[11px] leading-tight text-muted">Credit Analytics</span>
            </span>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-[1280px]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
