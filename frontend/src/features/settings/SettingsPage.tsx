import { useState } from "react";
import { Badge, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";

export function SettingsPage() {
  const { level, levels } = useLevel();
  const healthState = useAsync(() => api.health(), []);
  const [importing, setImporting] = useState(false);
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
        subtitle="This sprint runs as a single local learner. API keys and LLM calls stay in the backend."
      />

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
                <dd>{healthState.data.llm_provider}</dd>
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
