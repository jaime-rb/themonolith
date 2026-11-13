import { lazy, Suspense, useEffect } from "react";
import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { useProfile } from "./context/ProfileContext";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { ErrorBankPage } from "./features/errors/ErrorBankPage";
import { PracticePage } from "./features/exercises/PracticePage";
import { HistoryPage } from "./features/history/HistoryPage";
import { ListeningPage } from "./features/listening/ListeningPage";
import { MockExamsPage } from "./features/mock-exams/MockExamsPage";
import { ProfilePickerPage } from "./features/profiles/ProfilePickerPage";
import { ProgressPage } from "./features/progress/ProgressPage";
import { RephrasingPage } from "./features/rephrasing/RephrasingPage";
import { AdaptiveSessionPage } from "./features/sessions/AdaptiveSessionPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { SpeakingPage } from "./features/speaking/SpeakingPage";
import { TopicDetailPage } from "./features/topics/TopicDetailPage";
import { TopicsPage } from "./features/topics/TopicsPage";
import { VocabularyPage } from "./features/vocabulary/VocabularyPage";
import { WritingPage } from "./features/writing/WritingPage";
import { NotFoundPage } from "./pages/ComingSoonPage";
import { preloadSounds } from "./services/sound";

// Recharts is only needed on the Statistics screen, so it is loaded on demand.
const StatisticsPage = lazy(() =>
  import("./features/statistics/StatisticsPage").then((module) => ({
    default: module.StatisticsPage,
  })),
);

export default function App() {
  const { profile, loading } = useProfile();

  // The two feedback clips are a few kilobytes; fetching them while the learner
  // reads the dashboard means the first verdict does not wait for a download.
  useEffect(() => {
    preloadSounds();
  }, []);

  if (loading) return <Loading label="Iniciando Cambridge English Trainer…" />;
  if (!profile) return <ProfilePickerPage />;

  return (
    <Suspense fallback={<Loading label="Cargando…" />}>
      {/* Remounting on profile change guarantees every screen refetches its data. */}
      <Routes key={profile.id}>
        <Route element={<Layout />}>
          <Route index element={<DashboardPage />} />
          <Route path="session" element={<AdaptiveSessionPage />} />
          <Route path="practice" element={<TopicsPage />} />
          <Route path="practice/:topicId" element={<PracticePage />} />
          <Route path="grammar-vocabulary" element={<TopicsPage variant="catalog" />} />
          <Route path="rephrasing" element={<RephrasingPage />} />
          <Route path="vocabulary" element={<VocabularyPage />} />
          <Route path="topics/:topicId" element={<TopicDetailPage />} />
          <Route path="history" element={<HistoryPage />} />
          <Route path="statistics" element={<StatisticsPage />} />
          <Route path="writing" element={<WritingPage />} />
          <Route path="listening" element={<ListeningPage />} />
          <Route path="speaking" element={<SpeakingPage />} />
          <Route path="profiles" element={<ProfilePickerPage manage />} />
        <Route path="mock-exams" element={<MockExamsPage />} />
        <Route path="errors" element={<ErrorBankPage />} />
        <Route path="progress" element={<ProgressPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
      </Routes>
    </Suspense>
  );
}
