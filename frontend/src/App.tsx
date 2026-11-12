import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { useProfile } from "./context/ProfileContext";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { ErrorBankPage } from "./features/errors/ErrorBankPage";
import { PracticePage } from "./features/exercises/PracticePage";
import { HistoryPage } from "./features/history/HistoryPage";
import { ProfilePickerPage } from "./features/profiles/ProfilePickerPage";
import { ProgressPage } from "./features/progress/ProgressPage";
import { AdaptiveSessionPage } from "./features/sessions/AdaptiveSessionPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { TopicDetailPage } from "./features/topics/TopicDetailPage";
import { TopicsPage } from "./features/topics/TopicsPage";
import { ComingSoonPage, NotFoundPage } from "./pages/ComingSoonPage";

// Recharts is only needed on the Statistics screen, so it is loaded on demand.
const StatisticsPage = lazy(() =>
  import("./features/statistics/StatisticsPage").then((module) => ({
    default: module.StatisticsPage,
  })),
);

export default function App() {
  const { profile, loading } = useProfile();

  if (loading) return <Loading label="Starting Cambridge English Trainer…" />;
  if (!profile) return <ProfilePickerPage />;

  return (
    <Suspense fallback={<Loading label="Loading…" />}>
      {/* Remounting on profile change guarantees every screen refetches its data. */}
      <Routes key={profile.id}>
        <Route element={<Layout />}>
          <Route index element={<DashboardPage />} />
          <Route path="session" element={<AdaptiveSessionPage />} />
          <Route path="practice" element={<TopicsPage />} />
          <Route path="practice/:topicId" element={<PracticePage />} />
          <Route path="grammar-vocabulary" element={<TopicsPage variant="catalog" />} />
          <Route path="topics/:topicId" element={<TopicDetailPage />} />
          <Route path="history" element={<HistoryPage />} />
          <Route path="statistics" element={<StatisticsPage />} />
          <Route path="profiles" element={<ProfilePickerPage manage />} />
        <Route
          path="writing"
          element={
            <ComingSoonPage
              title="Writing"
              phase="Phase 3"
              description="Guided tasks, word limits and Cambridge criteria for Content, Communicative Achievement, Organisation and Language."
            />
          }
        />
        <Route
          path="listening"
          element={
            <ComingSoonPage
              title="Listening"
              phase="Phase 4"
              description="Audio playback with exam-style controls, transcript reveal and distractor analysis."
            />
          }
        />
        <Route
          path="speaking"
          element={
            <ComingSoonPage
              title="Speaking"
              phase="Phase 4"
              description="Recording, transcription and indicative assessment of fluency, pronunciation and language."
            />
          }
        />
        <Route
          path="mock-exams"
          element={
            <ComingSoonPage
              title="Mock Exams"
              phase="Phase 5"
              description="Timed full-exam simulations with per-part results and historical comparison."
            />
          }
        />
        <Route path="errors" element={<ErrorBankPage />} />
        <Route path="progress" element={<ProgressPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
      </Routes>
    </Suspense>
  );
}
