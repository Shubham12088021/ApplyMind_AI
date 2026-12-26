import { useState, useEffect, useRef } from "react";
import { motion, useReducedMotion } from "motion/react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  LayoutDashboard,
  MessageSquareText,
  BriefcaseBusiness,
  ChartNoAxesCombined,
  CalendarDays,
  Bell,
  Settings,
  PanelLeftClose,
  PanelLeftOpen,
  Layers3,
  Sun,
  Moon,
  Search,
  Plus,
  LogOut,
  Menu,
  ChevronDown,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../context/Auth";
import { get } from "../services/api";
const links = [
  ["/", "Dashboard", LayoutDashboard],
  ["/chat", "AI Assistant", MessageSquareText],
  ["/applications", "Applications", BriefcaseBusiness],
  ["/analytics", "Analytics", ChartNoAxesCombined],
  ["/calendar", "Calendar", CalendarDays],
  ["/reminders", "Reminders", Bell],
  ["/settings", "Settings", Settings],
];
export function Layout() {
  const { user, signOut } = useAuth(),
    nav = useNavigate(),
    loc = useLocation();
  const [collapsed, setCollapsed] = useState(false),
    [mobile, setMobile] = useState(false),
    [theme, setTheme] = useState(
      localStorage.getItem("applymind.theme") || "light",
    ),
    [query, setQuery] = useState(""),
    [profileOpen, setProfileOpen] = useState(false);
  const profileRef = useRef(null);
  const reduceMotion = useReducedMotion();
  useEffect(() => {
    if (!profileOpen) return;
    const close = (event) => {
      if (event.key === "Escape" || (event.type === "pointerdown" && !profileRef.current?.contains(event.target))) {
        setProfileOpen(false);
      }
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", close);
    };
  }, [profileOpen]);
  const notes = useQuery({
    queryKey: ["reminders"],
    queryFn: () => get("/reminders"),
  });
  const count = (notes.data || []).filter((r) => !r.completed).length;
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("applymind.theme", theme);
  }, [theme]);
  useEffect(() => setMobile(false), [loc.pathname]);
  const title =
    links.find(([path]) =>
      path === "/" ? loc.pathname === "/" : loc.pathname.startsWith(path),
    )?.[1] || "Workspace";
  const initials = user.name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0])
    .join("")
    .toUpperCase();
  return (
    <div className={"app-shell " + (collapsed ? "collapsed" : "")}>
      <aside className={"sidebar " + (mobile ? "mobile-open" : "")}>
        <div className="sidebar-top">
          <NavLink className="brand" to="/">
            <span className="logo">
              <Layers3 size={22} />
            </span>
            <span className="brand-text">
              ApplyMind <b>AI</b>
              <small>CAREER WORKSPACE</small>
            </span>
          </NavLink>
          <button
            className="icon collapse"
            aria-label="Collapse sidebar"
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? (
              <PanelLeftOpen size={18} />
            ) : (
              <PanelLeftClose size={18} />
            )}
          </button>
        </div>
        <div className="nav-label">WORKSPACE</div>
        <nav>
          {links.map(([path, label, Icon]) => (
            <NavLink key={path} to={path} end={path === "/"} title={label}>
              <Icon size={19} />
              <span>{label}</span>
              {path === "/reminders" && count > 0 && (
                <small className="nav-count">{count}</small>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <span className="nav-label">ACCOUNT</span>
          <NavLink to="/settings" className="profile-row">
            <span className="avatar">{initials}</span>
            <span className="profile-text">
              <strong>{user.name}</strong>
              <small>{user.email}</small>
            </span>
            <ChevronDown size={15} />
          </NavLink>
          <button
            className="logout-link"
            onClick={() =>
              signOut()
                .catch(() => {})
                .finally(() => nav("/login"))
            }
          >
            <LogOut size={18} />
            <span>Sign out</span>
          </button>
        </div>
      </aside>
      {mobile && (
        <button
          className="mobile-overlay"
          aria-label="Close menu"
          onClick={() => setMobile(false)}
        />
      )}
      <div className="main-shell">
        <header className="topbar">
          <div className="top-title">
            <button
              className="icon mobile-menu"
              aria-label="Open navigation"
              onClick={() => setMobile(!mobile)}
            >
              <Menu />
            </button>
            <span>{title}</span>
          </div>
          <div className="top-actions">
            <form
              className="quick-search"
              onSubmit={(e) => {
                e.preventDefault();
                nav("/applications?q=" + encodeURIComponent(query));
              }}
            >
              <Search size={17} />
              <input
                aria-label="Search applications"
                placeholder="Search applications…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </form>
            <button
              className="primary top-add"
              aria-label="Add application"
              onClick={() => nav("/applications?new=1")}
            >
              <Plus size={17} /> <span>Add application</span>
            </button>
            <button
              className="icon notification"
              aria-label={count + " pending reminders"}
              onClick={() => nav("/reminders")}
            >
              <Bell size={20} />
              {count > 0 && <i />}
            </button>
            <button
              className="icon"
              aria-label="Toggle theme"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? <Sun size={19} /> : <Moon size={19} />}
            </button>
            <div className="profile-menu" ref={profileRef}>
              <button className="avatar" aria-label="Profile and settings"
                aria-expanded={profileOpen} onClick={() => setProfileOpen(!profileOpen)}>
                {initials}
              </button>
              {profileOpen && (
                <motion.div className="profile-popover"
                  initial={reduceMotion ? false : { opacity: 0, y: -4 }}
                  animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.12 }}>
                  <div className="profile-popover-info"><strong>{user.name}</strong><small>{user.email}</small></div>
                  <button onClick={() => { setProfileOpen(false); nav("/settings"); }}>
                    <Settings size={17} /> Profile settings
                  </button>
                  <button onClick={() => signOut().catch(() => {}).finally(() => nav("/login"))}>
                    <LogOut size={17} /> Sign out
                  </button>
                </motion.div>
              )}
            </div>
          </div>
        </header>
        <main className="page">
          <Outlet context={{ theme, setTheme }} />
        </main>
      </div>
    </div>
  );
}
