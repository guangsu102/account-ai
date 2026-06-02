import { useState } from "react";
import { Outlet } from "react-router-dom";
import { Sidebar } from "./Sidebar";
import { Header } from "./Header";
import { useThemeStore } from "@/stores/themeStore";

export function AppLayout() {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const theme = useThemeStore((s) => s.theme);

  return (
    <div className={theme}>
      <div className="relative flex min-h-screen bg-background">
        <Sidebar
          collapsed={sidebarCollapsed}
          onToggle={() => setSidebarCollapsed((v) => !v)}
        />
        <div
          className="flex flex-1 flex-col transition-all duration-300"
          style={{
            marginLeft: sidebarCollapsed ? "var(--sidebar-collapsed)" : "var(--sidebar-width)",
          }}
        >
          <Header />
          <main className="flex-1 overflow-auto p-6">
            <div className="mx-auto max-w-[1600px] animate-fade-in">
              <Outlet />
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
