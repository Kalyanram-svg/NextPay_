import { Navigate, Route, Routes } from "react-router-dom";
import { Spinner } from "./components/ui";
import { useAuth } from "./context/AuthContext";
import AppLayout from "./layouts/AppLayout";
import Administration from "./pages/Administration";
import Analytics from "./pages/Analytics";
import AnomalyMonitor from "./pages/AnomalyMonitor";
import BulkPrediction from "./pages/BulkPrediction";
import CustomerDetails from "./pages/CustomerDetails";
import Customers from "./pages/Customers";
import DisputeTracker from "./pages/DisputeTracker";
import ModelInsights from "./pages/ModelInsights";
import Overview from "./pages/Overview";
import PortfolioInsights from "./pages/PortfolioInsights";
import Reports from "./pages/Reports";
import RiskAssessment from "./pages/RiskAssessment";
import Watchlist from "./pages/Watchlist";
import WhatIfSimulator from "./pages/WhatIfSimulator";

function Protected({ children }) {
  const { user, loading, demoError, retryDemoSession } = useAuth();
  if (loading) return <Spinner label="Loading NextPay…" />;
  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas p-6">
        <div className="w-full max-w-md rounded-2xl border border-line bg-card p-6 text-center shadow-sm">
          <h1 className="text-xl font-semibold text-ink">Unable to open NextPay</h1>
          <p className="mt-2 text-sm text-muted">{demoError || "Check that the backend and database are running, then try again."}</p>
          <button onClick={retryDemoSession} className="mt-5 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white">Retry connection</button>
        </div>
      </div>
    );
  }
  return children;
}

function AdminOnly({ children }) {
  const { user } = useAuth();
  // UI convenience only: the backend returns 403 for non-admins regardless.
  return user?.role === "ADMIN" ? children : <Navigate to="/" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Navigate to="/" replace />} />
      <Route path="/register" element={<Navigate to="/" replace />} />
      <Route path="/admin-login" element={<Navigate to="/" replace />} />
      <Route element={<Protected><AppLayout /></Protected>}>
        <Route index element={<Overview />} />
        <Route path="risk-assessment" element={<RiskAssessment />} />
        <Route path="what-if" element={<WhatIfSimulator />} />
        <Route path="customers" element={<Customers />} />
        <Route path="customers/:id" element={<CustomerDetails />} />
        <Route path="disputes" element={<DisputeTracker />} />
        <Route path="watchlist" element={<Watchlist />} />
        <Route path="portfolio-insights" element={<PortfolioInsights />} />
        <Route path="anomaly-monitor" element={<AnomalyMonitor />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="model-insights" element={<ModelInsights />} />
        <Route path="bulk-prediction" element={<BulkPrediction />} />
        <Route path="reports" element={<Reports />} />
        <Route path="administration" element={<AdminOnly><Administration /></AdminOnly>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
