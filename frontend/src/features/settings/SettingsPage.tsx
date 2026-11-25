import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useProfile } from "../../context/ProfileContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { ACCENTS, THEME_MODES, useTheme } from "../../context/ThemeContext";
import { isSoundEnabled, playSound, setSoundEnabled } from "../../services/sound";
import {
  MAX_AUTO_ADVANCE_DELAY_MS,
  MIN_AUTO_ADVANCE_DELAY_MS,
  isVocabAutoAdvanceEnabled,
  setVocabAutoAdvanceDelayMs,
  setVocabAutoAdvanceEnabled,
  vocabAutoAdvanceDelayMs,
} from "../../services/vocabularySettings";

export function SettingsPage() {
  const { level, levels, setLevel } = useLevel();
  const { profile, profiles, update, clearSelection } = useProfile();
  const healthState = useAsync(() => api.health(), []);
  const examState = useAsync(() => api.examOptions(), []);
  const [importing, setImporting] = useState(false);
  // Local to this device, so it is state read from storage rather than the
  // profile: sound on a shared laptop is a device question, not a learner one.
  const [sound, setSound] = useState(() => isSoundEnabled());
  // Same reasoning for the word-review pace: it is about this screen, not about
  // which learner is using it.
  const [autoAdvance, setAutoAdvance] = useState(() => isVocabAutoAdvanceEnabled());
  const [delaySeconds, setDelaySeconds] = useState(() =>
    (vocabAutoAdvanceDelayMs() / 1000).toFixed(1),
  );
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  async function importCatalog() {
    setImporting(true);
    setImportError(null);
    setReport(null);
    try {
      setReport(await api.importCatalog());
    } catch (caught) {
      setImportError(caught instanceof Error ? caught.message : "La importación ha fallado");
    } finally {
      setImporting(false);
    }
  }

  return (
    <div className="stack">
      <PageHeader
        title="Ajustes y entorno"
        subtitle="Los perfiles locales mantienen separado el historial de cada alumno. No hay contraseña; las claves de API y las llamadas al modelo se quedan en el backend."
        actions={
          <Link to="/profiles" className="button button--secondary">
            Manage profiles
          </Link>
        }
      />

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Perfiles</h2>
            <p>
              A profile identifies a learner on this device. It is not authentication: anyone with
              access to this computer can open any profile.
            </p>
          </div>
          <Badge tone="neutral">{profiles.length} profiles</Badge>
        </div>
        <dl className="facts">
          <div>
            <dt>Perfil activo</dt>
            <dd>{profile ? profile.display_name : "None"}</dd>
          </div>
          <div>
            <dt>Nivel preferido</dt>
            <dd>{profile?.preferred_level ?? level}</dd>
          </div>
        </dl>

        {profile && (
          <div className="filters filters--compact">
            <label className="field">
              <span>Nivel de práctica</span>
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
              <span>Objetivo de examen</span>
              <select
                value={profile.target_exam ?? ""}
                onChange={(event) =>
                  void update(profile.id, { target_exam: event.target.value || null })
                }
              >
                <option value="">Sin examen concreto</option>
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

      <AppearancePanel />

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Sonidos de respuesta</h2>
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
          <span>Reproducir un sonido cuando una respuesta es correcta o incorrecta</span>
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

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2>Repaso de palabras</h2>
            <p>
              En <strong>Completar el hueco</strong>, una respuesta correcta puede pasar sola a la
              siguiente palabra. Las respuestas falladas siempre esperan, porque el significado es
              lo que hay que leer.
            </p>
          </div>
          <Badge tone={autoAdvance ? "success" : "neutral"}>
            {autoAdvance ? "On" : "Off"}
          </Badge>
        </div>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={autoAdvance}
            onChange={(event) => {
              const next = event.target.checked;
              setAutoAdvance(next);
              setVocabAutoAdvanceEnabled(next);
            }}
          />
          <span>Pasar a la siguiente palabra automáticamente al acertar</span>
        </label>
        <label className="field">
          <span>Espera antes de avanzar (segundos)</span>
          <input
            type="number"
            min={MIN_AUTO_ADVANCE_DELAY_MS / 1000}
            max={MAX_AUTO_ADVANCE_DELAY_MS / 1000}
            step={0.1}
            value={delaySeconds}
            disabled={!autoAdvance}
            onChange={(event) => {
              const raw = event.target.value;
              setDelaySeconds(raw);
              const seconds = Number(raw.replace(",", "."));
              // Only persist a usable number: an empty or half-typed value
              // must not reset the stored delay to the minimum.
              if (Number.isFinite(seconds) && seconds > 0) {
                setVocabAutoAdvanceDelayMs(seconds * 1000);
              }
            }}
            onBlur={() => {
              // Show what actually got stored, so a value outside the range does
              // not look like it was accepted.
              setDelaySeconds((vocabAutoAdvanceDelayMs() / 1000).toFixed(1));
            }}
          />
        </label>
        <p className="muted">
          Por defecto 0,5 s: suficiente para ver que has acertado y corto para no frenar la sesión.
          La preferencia se guarda en este dispositivo y el interruptor también está en la propia
          tarjeta de repaso.
        </p>
      </section>

      <div className="columns">
        <section className="panel">
          <h2>Entorno</h2>
          {healthState.loading && !healthState.data ? (
            <Loading label="Comprobando la API…" />
          ) : healthState.error ? (
            <ErrorPanel message={healthState.error} onRetry={healthState.reload} />
          ) : healthState.data ? (
            <dl className="facts facts--single">
              <div>
                <dt>Estado</dt>
                <dd>
                  <Badge tone="success">{healthState.data.status}</Badge>
                </dd>
              </div>
              <div>
                <dt>Versión del backend</dt>
                <dd>{healthState.data.version}</dd>
              </div>
              <div>
                <dt>Entorno</dt>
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
                <dt>Temas importados</dt>
                <dd>{healthState.data.counts.topics}</dd>
              </div>
              <div>
                <dt>Ejercicios generados</dt>
                <dd>{healthState.data.counts.exercises}</dd>
              </div>
              <div>
                <dt>Respuestas registradas</dt>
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
          <h2>Niveles</h2>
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
            <h2>Mantenimiento del catálogo</h2>
            <p>Vuelve a importar el contenido JSON en SQLite. La operación es idempotente.</p>
          </div>
          <button
            type="button"
            className="button button--secondary"
            onClick={() => void importCatalog()}
            disabled={importing}
          >
            {importing ? "Importando…" : "Reimportar catálogo"}
          </button>
        </div>
        {importError && <ErrorPanel message={importError} />}
        {report && (
          <pre className="code-block">{JSON.stringify(report, null, 2)}</pre>
        )}
      </section>

      <section className="panel">
        <h2>Datos y privacidad</h2>
        <ul className="check-list">
          <li>Los intentos solo se añaden: las respuestas nunca se reescriben.</li>
          <li>El progreso se recalcula a partir de los intentos, no se edita a mano.</li>
          <li>Los ejercicios guardan el proveedor, el modelo, la versión del prompt y el resultado de la validación.</li>
          <li>En el banco local solo se guarda contenido curado; el audio del usuario todavía no se graba.</li>
          <li>La exportación y el borrado de datos están previstos para la fase 6.</li>
        </ul>
      </section>
    </div>
  );
}

/**
 * Appearance: light, dark or follow the system, plus the accent colour.
 *
 * Saved on the profile, so two learners sharing a device can each keep their own
 * theme and it follows them to another browser.
 */
function AppearancePanel() {
  const { mode, resolved, accent, setMode, setAccent } = useTheme();

  return (
    <section className="panel">
      <div className="panel__header">
        <div>
          <h2>Apariencia</h2>
          <p>
            Se guarda en tu perfil, así que cada alumno del dispositivo conserva su tema y lo
            mantiene al entrar desde otro navegador.
          </p>
        </div>
        <Badge tone="neutral">{resolved === "dark" ? "Oscuro" : "Claro"}</Badge>
      </div>

      <div className="field">
        <span>Tema</span>
        <div className="segmented" role="group" aria-label="Tema">
          {THEME_MODES.map((option) => (
            <button
              key={option.value}
              type="button"
              className={mode === option.value ? "segmented__item is-on" : "segmented__item"}
              aria-pressed={mode === option.value}
              onClick={() => setMode(option.value)}
            >
              {option.label}
            </button>
          ))}
        </div>
        <p className="muted">
          «Sistema» sigue la preferencia del sistema operativo y cambia al anochecer si el
          dispositivo lo hace.
        </p>
      </div>

      <div className="field">
        <span>Color de acento</span>
        <div className="swatch-row" role="group" aria-label="Color de acento">
          {ACCENTS.map((option) => (
            <button
              key={option.name}
              type="button"
              className={accent === option.name ? "swatch is-on" : "swatch"}
              style={{ background: option.swatch }}
              aria-pressed={accent === option.name}
              aria-label={option.label}
              title={option.label}
              onClick={() => setAccent(option.name)}
            >
              {accent === option.name && <span aria-hidden="true">✓</span>}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
