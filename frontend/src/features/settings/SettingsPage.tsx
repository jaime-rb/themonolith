import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useProfile } from "../../context/ProfileContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { isSoundEnabled, playSound, setSoundEnabled } from "../../services/sound";

export function SettingsPage() {
  const { level, levels, setLevel } = useLevel();
  const { profile, profiles, update, clearSelection } = useProfile();
  const healthState = useAsync(() => api.health(), []);
  const examState = useAsync(() => api.examOptions(), []);
  const [importing, setImporting] = useState(false);
  // Local to this device, so it is state read from storage rather than the
  // profile: sound on a shared laptop is a device question, not a learner one.
  const [sound, setSound] = useState(() => isSoundEnabled());
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  async function importCatalog() {
    setImporting(true);
    setImportError(null);
    setReport(null);
    try {
      setReport(await api.importCatalog());
    } catch (caught) {
      setImportError(caught instanceof Error ? caught.message : "Import failed");
    } finally {
      setImporting(false);
    }
  }

  return (
    <div className="stack">
      <PageHeader
        title="Settings & runtime"
        subtitle="Local profiles keep each learner's history separate. There is no password; API keys and LLM calls stay in the backend."
        actions={
          <Link to="/profiles" className="button button--secondary">
            Manage profiles
          </Link>
        }
      />

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Profiles</h2>
            <p>
              A profile identifies a learner on this device. It is not authentication: anyone with
              access to this computer can open any profile.
            </p>
          </div>
          <Badge tone="neutral">{profiles.length} profiles</Badge>
        </div>
        <dl className="facts">
          <div>
            <dt>Active profile</dt>
            <dd>{profile ? profile.display_name : "None"}</dd>
          </div>
          <div>
            <dt>Preferred level</dt>
            <dd>{profile?.preferred_level ?? level}</dd>
          </div>
        </dl>

        {profile && (
          <div className="filters filters--compact">
            <label className="field">
              <span>Practice level</span>
              <select
                value={profile.preferred_level ?? level}
                onChange={(event) => {
                  const next = event.target.value;
                  setLevel(next);
                  void update(profile.id, { preferred_level: next });
                }}
              >
                {levels.map((entry) => (
                  <option key={entry.code} value={entry.code}>
                    {entry.code} · {entry.exam_name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Exam goal</span>
              <select
                value={profile.target_exam ?? ""}
                onChange={(event) =>
                  void update(profile.id, { target_exam: event.target.value || null })
                }
              >
                <option value="">No specific exam</option>
                {(examState.data ?? []).map((exam) => (
                  <option key={exam.id} value={exam.id}>
                    {exam.level} · {exam.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}

        <p className="muted">
          Practice level sets the difficulty of the content. Exam goal sets what you are preparing
          for; both are independent, so you can practise B2 grammar while aiming at C1 Advanced.
        </p>
        <div className="button-row">
          <Link to="/profiles" className="button button--small">
            Switch, rename or delete
          </Link>
          <button
            type="button"
            className="button button--small button--secondary"
            onClick={() => void clearSelection()}
          >
            Sign out of this device
          </button>
        </div>
      </section>

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Answer sounds</h2>
            <p>
              A short clip when you answer, so you do not have to look away from the question to
              know whether it was right. It plays once per submission, not once per item, and
              &quot;Not sure&quot; in the word review stays silent because it is not a verdict.
            </p>
          </div>
          <Badge tone={sound ? "success" : "neutral"}>{sound ? "On" : "Off"}</Badge>
        </div>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={sound}
            onChange={(event) => {
              const next = event.target.checked;
              setSound(next);
              setSoundEnabled(next);
              if (next) playSound("correct");
            }}
          />
          <span>Play a sound when an answer is right or wrong</span>
        </label>
        <div className="button-row">
          <button
            type="button"
            className="button button--small button--secondary"
            onClick={() => playSound("correct")}
            disabled={!sound}
          >
            Test correct
          </button>
          <button
            type="button"
            className="button button--small button--secondary"
            onClick={() => playSound("incorrect")}
            disabled={!sound}
          >
            Test incorrect
          </button>
        </div>
        <p className="muted">
          The preference is stored on this device rather than on the profile, so it carries over
          when you switch learner and is cleared only with the site data.
        </p>
      </section>

      <div className="columns">
        <section className="panel">
          <h2>Runtime</h2>
          {healthState.loading && !healthState.data ? (
            <Loading label="Checking API…" />
          ) : healthState.error ? (
            <ErrorPanel message={healthState.error} onRetry={healthState.reload} />
          ) : healthState.data ? (
            <dl className="facts facts--single">
              <div>
                <dt>Status</dt>
                <dd>
                  <Badge tone="success">{healthState.data.status}</Badge>
                </dd>
              </div>
              <div>
                <dt>Backend version</dt>
                <dd>{healthState.data.version}</dd>
              </div>
              <div>
                <dt>Environment</dt>
                <dd>{healthState.data.environment}</dd>
              </div>
              <div>
                <dt>LLM provider</dt>
                <dd>
                  {healthState.data.llm_provider}{" "}
                  <Badge tone={healthState.data.llm_ready ? "success" : "warning"}>
                    {healthState.data.llm_ready ? "ready" : "missing key"}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt>LLM model</dt>
                <dd>{healthState.data.llm_model}</dd>
              </div>
              <div>
                <dt>Topics imported</dt>
                <dd>{healthState.data.counts.topics}</dd>
              </div>
              <div>
                <dt>Exercises generated</dt>
                <dd>{healthState.data.counts.exercises}</dd>
              </div>
              <div>
                <dt>Answers recorded</dt>
                <dd>{healthState.data.counts.attempts}</dd>
              </div>
            </dl>
          ) : null}
          <p className="muted">
            Interactive API documentation is available at{" "}
            <a className="text-link" href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">
              /docs
            </a>
            .
          </p>
        </section>

        <section className="panel">
          <h2>Levels</h2>
          <ul className="link-list">
            {levels.map((entry) => (
              <li key={entry.code}>
                <strong>{entry.code}</strong> · {entry.exam_name}
                <span className="muted">
                  {" "}
                  · {entry.topics_count} topics{entry.code === level ? " · selected" : ""}
                </span>
              </li>
            ))}
          </ul>
          <p className="muted">
            Practice level and exam target are independent. B1 and C1 are the pilot levels for this
            sprint; A2, B2 and C2 share the same data model.
          </p>
        </section>
      </div>

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Catalogue maintenance</h2>
            <p>Re-import JSON content into SQLite. The operation is idempotent.</p>
          </div>
          <button
            type="button"
            className="button button--secondary"
            onClick={() => void importCatalog()}
            disabled={importing}
          >
            {importing ? "Importing…" : "Re-import catalogue"}
          </button>
        </div>
        {importError && <ErrorPanel message={importError} />}
        {report && (
          <pre className="code-block">{JSON.stringify(report, null, 2)}</pre>
        )}
      </section>

      <section className="panel">
        <h2>Data & privacy</h2>
        <ul className="check-list">
          <li>Attempts are append-only: answers are never rewritten.</li>
          <li>Progress is recomputed from attempts, not edited manually.</li>
          <li>Exercises keep the provider, model, prompt version and validation result.</li>
          <li>Only curated content is stored in the offline bank; user audio is not recorded yet.</li>
          <li>Export and delete-data endpoints are scheduled for Phase 6.</li>
        </ul>
      </section>
    </div>
  );
}
