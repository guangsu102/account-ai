import { NavLink, useLocation } from "react-router-dom";
import { cn } from "@/lib/utils";
import {
  LayoutDashboard,
  Users,
  Layers,
  Waves,
  CreditCard,
  Mail,
  ListTodo,
  Settings,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  Activity,
  Zap,
  ShieldAlert,
} from "lucide-react";

interface SidebarProps {
  collapsed: boolean;
  onToggle: () => void;
}

const navItems = [
  { group: "运营", items: [
    { label: "概览仪表盘", icon: LayoutDashboard, to: "/dashboard" },
    { label: "成品账号", icon: Users, to: "/accounts" },
  ]},
  { group: "可用账号", items: [
    { label: "Cursor 可用账号", icon: Sparkles, to: "/available-accounts/cursor", color: "text-blue-500" },
    { label: "Windsurf 可用账号", icon: Waves, to: "/available-accounts/windsurf", color: "text-cyan-500" },
  ]},
  { group: "资产管理", items: [
    { label: "信用卡", icon: CreditCard, to: "/cards" },
    { label: "邮箱资产", icon: Mail, to: "/emails" },
  ]},
  { group: "监控", items: [
    { label: "队列监控", icon: Activity, to: "/monitor/queue" },
    { label: "调度器", icon: Zap, to: "/monitor/schedulers" },
    { label: "熔断管理", icon: ShieldAlert, to: "/monitor/breaker" },
  ]},
  { group: "系统", items: [
    { label: "任务中心", icon: ListTodo, to: "/tasks" },
    { label: "系统配置", icon: Settings, to: "/settings" },
  ]},
];

export function Sidebar({ collapsed, onToggle }: SidebarProps) {
  const location = useLocation();

  return (
    <aside
      className={cn(
        "fixed left-0 top-0 z-40 flex h-full flex-col border-r border-border bg-card transition-all duration-300",
        collapsed ? "w-[var(--sidebar-collapsed)]" : "w-[var(--sidebar-width)]"
      )}
    >
      {/* Logo */}
      <div className="flex h-16 items-center border-b border-border px-4">
        <div className="flex items-center gap-2 overflow-hidden">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-purple-600 shadow-lg shadow-blue-500/20">
            <Sparkles className="h-4 w-4 text-white" />
          </div>
          {!collapsed && (
            <div className="flex flex-col">
              <span className="text-sm font-bold tracking-tight text-foreground">
                Account Console
              </span>
              <span className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                Admin Console
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto py-4">
        {navItems.map((group) => (
          <div key={group.group} className="mb-4">
            {!collapsed && (
              <div className="mb-1 px-4 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                {group.group}
              </div>
            )}
            {group.items.map((item) => {
              const isActive =
                location.pathname === item.to ||
                (item.to !== "/dashboard" && location.pathname.startsWith(item.to));

              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={cn(
                    "group relative mx-2 flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-all duration-200",
                    isActive
                      ? "bg-primary/10 text-primary"
                      : "text-muted-foreground hover:bg-accent hover:text-foreground"
                  )}
                  title={collapsed ? item.label : undefined}
                >
                  {isActive && (
                    <div className="absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-primary" />
                  )}
                  <item.icon
                    className={cn(
                      "h-4 w-4 shrink-0 transition-colors",
                      (item as { color?: string }).color,
                      isActive ? "text-primary" : "group-hover:text-foreground"
                    )}
                  />
                  {!collapsed && <span>{item.label}</span>}
                </NavLink>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Collapse Toggle */}
      <div className="border-t border-border p-3">
        <button
          onClick={onToggle}
          className="flex w-full items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
        >
          {collapsed ? (
            <ChevronRight className="h-4 w-4" />
          ) : (
            <>
              <ChevronLeft className="h-4 w-4" />
              <span className="text-xs">收起</span>
            </>
          )}
        </button>
      </div>
    </aside>
  );
}
