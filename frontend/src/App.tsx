import { Routes, Route, Navigate } from "react-router-dom";
import { AppLayout } from "@/components/layout/AppLayout";
import DashboardPage from "@/pages/DashboardPage";
import AccountsPage from "@/pages/AccountsPage";
import AvailableAccountsPage from "@/pages/AvailableAccountsPage";
import AvailableAccountsWindsurfPage from "@/pages/AvailableAccountsWindsurfPage";
import CardsPage from "@/pages/CardsPage";
import EmailsPage from "@/pages/EmailsPage";
import TasksPage from "@/pages/TasksPage";
import SettingsPage from "@/pages/SettingsPage";
import QueueMonitorPage from "@/pages/monitor/QueueMonitorPage";
import SchedulersPage from "@/pages/monitor/SchedulersPage";
import CardBreakerPage from "@/pages/monitor/CardBreakerPage";
import PlatformDetailPage from "@/pages/PlatformDetailPage";

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<DashboardPage />} />
        <Route path="accounts" element={<AccountsPage />} />
        <Route path="available-accounts/cursor" element={<AvailableAccountsPage />} />
        <Route path="available-accounts/windsurf" element={<AvailableAccountsWindsurfPage />} />
        <Route path="pools/cursor" element={<Navigate to="/available-accounts/cursor" replace />} />
        <Route path="pools/windsurf" element={<Navigate to="/available-accounts/windsurf" replace />} />
        <Route path="cards" element={<CardsPage />} />
        <Route path="emails" element={<EmailsPage />} />
        <Route path="tasks" element={<TasksPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="monitor/queue" element={<QueueMonitorPage />} />
        <Route path="monitor/schedulers" element={<SchedulersPage />} />
        <Route path="monitor/breaker" element={<CardBreakerPage />} />
        <Route path="platforms/:key" element={<PlatformDetailPage />} />
      </Route>
    </Routes>
  );
}
