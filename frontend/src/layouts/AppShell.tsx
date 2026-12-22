import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bot,
  Building2,
  Compass,
  FileSpreadsheet,
  Globe,
  Landmark,
  LayoutDashboard,
  LogOut,
  Menu,
  SearchCheck,
  Settings,
  Share2,
  ShieldAlert,
  ShieldCheck,
  KeyRound,
  Inbox,
  Users,
  CalendarClock,
  Target,
  X,
} from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { clearInAppNavigation, recordInAppNavigation } from "@/components/BackButton";
import { UserAvatar } from "@/components/UserAvatar";

const SCROLL_STORAGE_KEY = "bizscope_scroll_positions";

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  managerOrAdmin?: boolean;
  adminOnly?: boolean;
  rootAdminOnly?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/organizations", label: "Organization Management", icon: Landmark, rootAdminOnly: true },
  { to: "/discover", label: "Discover Businesses", icon: Compass },
  { to: "/businesses", label: "All Businesses", icon: Building2 },
  { to: "/audit", label: "Website Audits", icon: Globe },
  { to: "/security", label: "Security Analysis", icon: ShieldAlert },
  { to: "/seo", label: "SEO Analysis", icon: SearchCheck },
  { to: "/social", label: "Social & Ads Audit", icon: Share2 },
  { to: "/ai", label: "AI Intelligence", icon: Bot },
  { to: "/leads", label: "Opportunity Leads", icon: Target },
  { to: "/reports", label: "Reports", icon: FileSpreadsheet },
  { to: "/monitoring", label: "Monitoring", icon: Activity },
  { to: "/settings", label: "Profile & Settings", icon: Settings },
  { to: "/employees", label: "Employees & Team", icon: ShieldCheck, managerOrAdmin: true },
  { to: "/admin", label: "Admin Console", icon: ShieldCheck, managerOrAdmin: true },
  { to: "/admin/security", label: "Security Monitoring", icon: ShieldCheck, adminOnly: true },
  { to: "/admin/api-management", label: "API Management", icon: KeyRound, rootAdminOnly: true },
  { to: "/admin/login-management", label: "Login & Management", icon: Users, adminOnly: true },
  { to: "/admin/contact-inquiries", label: "Customer Messages", icon: Inbox, rootAdminOnly: true },
  { to: "/followups", label: "Follow-Ups", icon: CalendarClock },
];

export function AppShell() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const navigationType = useNavigationType();
  const [menuOpen, setMenuOpen] = useState(false);
  const currentRouteKey = `${location.pathname}${location.search}`;
  const prevRouteRef = useRef<string>(currentRouteKey);

  useEffect(() => {
    recordInAppNavigation(currentRouteKey, navigationType);
  }, [currentRouteKey, navigationType]);

  // Save scroll position per route & restore when navigating back (POP)
  useEffect(() => {
    const handleScroll = () => {
      try {
        const raw = sessionStorage.getItem(SCROLL_STORAGE_KEY);
        const map: Record<string, number> = raw ? (JSON.parse(raw) as Record<string, number>) : {};
        map[currentRouteKey] = window.scrollY;
        sessionStorage.setItem(SCROLL_STORAGE_KEY, JSON.stringify(map));
      } catch {
        // Ignore storage quota errors
      }
    };
    window.addEventListener("scroll", handleScroll, { passive: true });
    return () => window.removeEventListener("scroll", handleScroll);
  }, [currentRouteKey]);

  useEffect(() => {
    if (prevRouteRef.current !== currentRouteKey) {
      prevRouteRef.current = currentRouteKey;
      if (navigationType === "POP") {
        try {
          const raw = sessionStorage.getItem(SCROLL_STORAGE_KEY);
          const map: Record<string, number> = raw ? (JSON.parse(raw) as Record<string, number>) : {};
          const savedY = map[currentRouteKey] ?? 0;
          requestAnimationFrame(() => {
            setTimeout(() => window.scrollTo({ top: savedY, behavior: "auto" }), 60);
          });
        } catch {
          // Ignore
        }
      } else {
        window.scrollTo({ top: 0, behavior: "auto" });
      }
    }
  }, [currentRouteKey, navigationType]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const toggleMenu = () => {
    setMenuOpen((prev) => !prev);
  };

  const isAdminOnly =
    user?.role === "admin" || user?.role === "super_admin" || Boolean(user?.is_root_admin);
  const isManagerOrAdmin = isAdminOnly || user?.role === "manager";
  const isViewer = user?.role === "viewer";
  const isRootAdmin = Boolean(user?.is_root_admin);
  const visibleNav = NAV_ITEMS.filter(
    (item) =>
      (!item.managerOrAdmin || isManagerOrAdmin) &&
      (!item.adminOnly || isAdminOnly) &&
      (!item.rootAdminOnly || isRootAdmin)
  );

  const handleLogout = async () => {
    clearInAppNavigation();
    await logout();
    navigate("/login");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-navy-900 text-slate-200">
      <div className="flex items-center justify-between px-5 py-4 border-b border-slate-800">
        <Link to="/dashboard" className="flex items-center gap-2.5">
          <div className="h-8 w-8 rounded-lg bg-blue-600 flex items-center justify-center text-white">
            <BarChart3 className="h-5 w-5" />
          </div>
          <div>
            <span className="text-base font-bold text-white tracking-tight">BizScope AI</span>
            <p className="text-[11px] text-slate-400 leading-none mt-0.5">Intelligence Suite</p>
          </div>
        </Link>
        <button
          type="button"
          onClick={() => setMenuOpen(false)}
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white transition-colors"
          aria-label="Close navigation menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
        {visibleNav.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => {
                if (window.innerWidth < 768) setMenuOpen(false);
              }}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-blue-600 text-white"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="flex-1 truncate">{item.label}</span>
              {item.rootAdminOnly && (
                <span className="rounded bg-amber-500/20 border border-amber-400/40 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wider text-amber-300">
                  Root
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-slate-800 p-4">
        <div className="mb-3 flex items-center gap-2.5">
          <UserAvatar
            name={user?.full_name}
            imageUrl={user?.profile_image_url}
            size="md"
            className="border-slate-600"
          />
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold text-white truncate">{user?.full_name}</p>
            {user?.job_title && (
              <p className="text-[11px] text-slate-300 truncate">{user.job_title}</p>
            )}
            <p className="text-[11px] text-slate-400 truncate">{user?.organization_name}</p>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              {user?.is_root_admin ? (
                <span className="inline-block rounded bg-amber-500/20 border border-amber-400/40 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-amber-300">
                  Root Admin
                </span>
              ) : (
                <span className="inline-block rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-blue-300">
                  {user?.admin_level === "ADMIN" ? "Admin" : user?.role?.replace("_", " ")}
                </span>
              )}
            </div>
          </div>
        </div>
        <button
          onClick={handleLogout}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800 hover:text-white transition-colors"
        >
          <LogOut className="h-4 w-4" />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen w-full flex bg-slate-50">
      {/* Non-Blocking Side Navigation Drawer (Push Layout so Rest of Screen Works Normally) */}
      <aside
        aria-label="Primary navigation"
        className={`shrink-0 sticky top-0 h-screen overflow-hidden bg-navy-900 transition-all duration-200 ${
          menuOpen ? "w-56 sm:w-64 border-r border-slate-800" : "w-0 border-r-0"
        }`}
      >
        <div className="w-56 sm:w-64 h-full">{sidebarContent}</div>
      </aside>

      {/* Full-Screen Main Content */}
      <div className="flex-1 flex flex-col w-full min-w-0">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white px-3 py-2.5 sm:px-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={toggleMenu}
              className="inline-flex items-center justify-center rounded-lg border border-slate-200 bg-white p-2 text-slate-700 hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 transition-colors shrink-0"
              aria-label="Toggle navigation menu"
              aria-expanded={menuOpen}
              title={menuOpen ? "Close menu" : "Open menu"}
            >
              <Menu className="h-5 w-5" />
            </button>
            <Link to="/dashboard" className="flex items-center gap-2 shrink-0">
              <div className="h-7 w-7 rounded-md bg-navy-900 flex items-center justify-center text-white">
                <BarChart3 className="h-4 w-4" />
              </div>
              <span className="text-sm font-bold text-slate-900 hidden sm:inline">BizScope AI</span>
            </Link>
            <span className="text-slate-300 hidden sm:inline">/</span>
            <span className="text-sm font-medium text-slate-600 truncate">
              <strong className="text-slate-900">{user?.organization_name}</strong>
            </span>
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-500 shrink-0">
            {isViewer ? (
              <span className="rounded-lg bg-slate-100 px-3 py-1.5 font-medium text-slate-600">
                Read-Only Viewer Profile
              </span>
            ) : (
              <Link
                to="/discover"
                className="rounded-lg bg-blue-50 px-3 py-1.5 font-medium text-blue-700 hover:bg-blue-100 transition-colors"
              >
                + Discover Businesses
              </Link>
            )}
            <Link
              to="/settings"
              className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 pl-1 pr-2.5 py-1 hover:bg-slate-100 transition-colors"
              title="Open Profile & Settings"
            >
              <UserAvatar
                name={user?.full_name}
                imageUrl={user?.profile_image_url}
                size="xs"
              />
              <span className="hidden md:inline text-xs font-medium text-slate-700 max-w-[120px] truncate">
                {user?.full_name}
              </span>
            </Link>
          </div>
        </header>

        <main className="flex-1 w-full p-2 sm:p-3">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
