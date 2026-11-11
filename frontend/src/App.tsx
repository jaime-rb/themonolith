import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { ErrorBankPage } from "./features/errors/ErrorBankPage";
import { PracticePage } from "./features/exercises/PracticePage";
import { HistoryPage } from "./features/history/HistoryPage";
import { ProgressPage } from "./features/progress/ProgressPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { TopicDetailPage } from "./features/topics/TopicDetailPage";
import { TopicsPage } from "./features/topics/TopicsPage";
import { ComingSoonPage, NotFoundPage } from "./pages/ComingSoonPage";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<DashboardPage />} />
        <Route path="practice" element={<TopicsPage />} />
        <Route path="practice/:topicId" element={<PracticePage />} />
        <Route path="grammar-vocabulary" element={<TopicsPage variant="catalog" />} />
        <Route path="topics/:topicId" element={<TopicDetailPage />} />
        <Route path="history" element={<HistoryPage />} />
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
  );
}
