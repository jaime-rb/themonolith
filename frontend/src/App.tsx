import { lazy, Suspense, useEffect, type ReactNode } from "react";
import { Link, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Loading, PageHeader } from "./components/ui";
import { useLevel } from "./context/LevelContext";
import { useProfile } from "./context/ProfileContext";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { ErrorBankPage } from "./features/errors/ErrorBankPage";
import { PracticePage } from "./features/exercises/PracticePage";
import { HistoryPage } from "./features/history/HistoryPage";
import { LessonsPage } from "./features/lessons/LessonsPage";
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

  if (loading) return <Loading label="Iniciando el entrenador…" />;
  if (!profile) return <ProfilePickerPage />;

  return (
    <Suspense fallback={<Loading label="Cargando…" />}>
      {/* Remounting on profile change guarantees every screen refetches its data. */}
      <Routes key={profile.id}>
        <Route element={<Layout />}>
          <Route index element={<DashboardPage />} />
          <Route path="session" element={<AdaptiveSessionPage />} />
          <Route path="practice" element={<TopicsPage />} />
          {/* Practice started from a lesson block. Declared before the topic
              route because a guide block is not a catalogue topic: it may have
              none at all, and its exercise is generated from the block. */}
          <Route path="practice/guide/:level/:slug" element={<PracticePage />} />
          <Route path="practice/:topicId" element={<PracticePage />} />
          <Route path="lessons" element={<LessonsPage />} />
          <Route path="grammar-vocabulary" element={<TopicsPage variant="catalog" />} />
          <Route
            path="rephrasing"
            element={
              <CambridgeOnly>
                <RephrasingPage />
              </CambridgeOnly>
            }
          />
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

/**
 * Renders its children only while the active language is Cambridge English.
 *
 * The Re-phrasing section practises key word transformations, a Use of English
 * Part 4 task with no Norskprøven equivalent. Hiding the nav link is not
 * enough: a bookmark or a typed URL would still open it and generate English
 * content inside a Norwegian profile.
 */
function CambridgeOnly({ children }: { children: ReactNode }) {
  const { language, levelsLoading } = useLevel();
  if (levelsLoading) return null;
  if (language !== "en") {
    return (
      <div className="stack">
        <PageHeader
          title="Sección no disponible"
          subtitle="Rephrasing practica las transformaciones de Cambridge (Use of English, Part 4). El Norskprøven no incluye esta tarea, así que no está disponible en noruego."
        />
        <Link to="/practice" className="button">
          Ir a la práctica
        </Link>
      </div>
    );
  }
  return <>{children}</>;
}
