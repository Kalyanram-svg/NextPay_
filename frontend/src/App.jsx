import { Navigate, Route, Routes } from "react-router-dom";
import AppLayout from "./layouts/AppLayout";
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

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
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
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
