import React, { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { apiClient, ApiError } from "./api/client";
import { Layout } from "./components/Layout";
import { LoadingPanel } from "./components/StatePanels";
import type { HealthResponse } from "./types/api";

const OverviewPage = lazy(() =>
  import("./pages/OverviewPage").then((m) => ({ default: m.OverviewPage }))
);
const DecisionsPage = lazy(() =>
  import("./pages/DecisionsPage").then((m) => ({ default: m.DecisionsPage }))
);
const DecisionDetailPage = lazy(() =>
  import("./pages/DecisionDetailPage").then((m) => ({ default: m.DecisionDetailPage }))
);
const RequestWorkspacePage = lazy(() =>
  import("./pages/RequestWorkspacePage").then((m) => ({ default: m.RequestWorkspacePage }))
);
const CampaignPerformancePage = lazy(() =>
  import("./pages/CampaignPerformancePage").then((m) => ({ default: m.CampaignPerformancePage }))
);
const CreativeAnalysisPage = lazy(() =>
  import("./pages/CreativeAnalysisPage").then((m) => ({ default: m.CreativeAnalysisPage }))
);
const ReportsPage = lazy(() =>
  import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage }))
);

export const AppRoutes: React.FC = () => {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [refreshing, setRefreshing] = useState(false);

  const loadHealth = useCallback((signal?: AbortSignal) => {
    setRefreshing(true);
    setHealthError(null);
    return apiClient
      .getHealth(signal)
      .then((res) => setHealth(res))
      .catch((err: unknown) => {
        if ((err as Error).name === "AbortError") return;
        setHealthError(err instanceof ApiError || err instanceof Error ? err.message : "API unreachable");
      })
      .finally(() => setRefreshing(false));
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadHealth(controller.signal);
    return () => controller.abort();
  }, [loadHealth, refreshKey]);

  const handleRefresh = () => {
    setRefreshKey((k) => k + 1);
  };

  return (
    <Suspense fallback={<LoadingPanel label="Loading workspace..." />}>
      <Routes>
        <Route
          element={
            <Layout
              health={health}
              healthError={healthError}
              refreshing={refreshing}
              onRefresh={handleRefresh}
            />
          }
        >
          <Route path="/" element={<OverviewPage refreshKey={refreshKey} />} />
          <Route path="/decisions" element={<DecisionsPage refreshKey={refreshKey} />} />
          <Route path="/decisions/:caseId" element={<DecisionDetailPage refreshKey={refreshKey} />} />
          <Route path="/request" element={<RequestWorkspacePage />} />
          <Route path="/campaigns" element={<CampaignPerformancePage refreshKey={refreshKey} />} />
          <Route path="/creative" element={<CreativeAnalysisPage refreshKey={refreshKey} />} />
          <Route path="/reports" element={<ReportsPage refreshKey={refreshKey} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </Suspense>
  );
};

export default AppRoutes;
