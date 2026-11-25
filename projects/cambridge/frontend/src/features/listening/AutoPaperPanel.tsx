import { useEffect, useState } from "react";
import { Badge, ErrorPanel } from "../../components/ui";
import { api } from "../../services/api";
import type { ListeningPaper, PaperParts } from "../../types";

interface Props {
  level: string;
  onCreated: (paper: ListeningPaper) => void;
  onClose: () => void;
}

const STATUS_TONE: Record<string, "success" | "warning" | "danger"> = {
  CREATED: "success",
  SKIPPED: "warning",
  FAILED: "danger",
};

/**
 * Generate a whole listening paper with no source material.
 *
 * The model writes an original script for each part and the questions about it,
 * so there is no audio and nothing is copied from published exams. A theme is
 * optional; without one the model picks a plausible exam-style subject.
 */
export function AutoPaperPanel({ level, onCreated, onClose }: Props) {
  const [parts, setParts] = useState<PaperParts | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [theme, setTheme] = useState("");
  const [playLimit, setPlayLimit] = useState(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paper, setPaper] = useState<ListeningPaper | null>(null);

  useEffect(() => {
    let active = true;
    setSelected([]);
    void api
      .paperParts(level)
      .then((value) => {
        if (!active) return;
        setParts(value);
        setSelected(value.generatable.map((entry) => entry.part));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [level]);

  function toggle(part: number) {
    setSelected((current) =>
      current.includes(part) ? current.filter((value) => value !== part) : [...current, part],
    );
  }

  async function generate() {
    if (selected.length === 0) {
      setError("Selecciona al menos una parte.");
      return;
    }
    setBusy(true);
    setError(null);
    setPaper(null);
    try {
      const form = new FormData();
      form.set("level", level);
      form.set("parts", selected.join(","));
      form.set("play_limit", String(playLimit));
      if (theme.trim()) form.set("theme", theme.trim());
      const created = await api.generateAutoPaper(form);
      setPaper(created);
      onCreated(created);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo generar el examen");
    } finally {
      setBusy(false);
    }
  }

  const totalItems = (parts?.generatable ?? [])
    .filter((entry) => selected.includes(entry.part))
    .reduce((sum, entry) => sum + entry.item_count, 0);

  return (
    <div className="creator">
      <div className="panel__header">
        <div>
          <h3>Generar un examen de listening completo</h3>
          <p className="muted">
            El modelo escribe un guion original para cada parte y las preguntas correspondientes. No
            se copia nada de exámenes publicados y no hace falta audio: tu navegador lee el guion en
            voz alta.
          </p>
        </div>
        <button type="button" className="button button--secondary button--small" onClick={onClose}>
          Cerrar
        </button>
      </div>

      {error && <ErrorPanel message={error} />}

      <label className="field">
        <span>Temática (opcional)</span>
        <input
          type="text"
          value={theme}
          onChange={(event) => setTheme(event.target.value)}
          placeholder="p. ej. transporte urbano, una entrevista de trabajo, adaptación climática"
        />
      </label>
      <p className="muted">
        Si lo dejas vacío, el modelo elige un tema verosímil de examen. La temática orienta la
        situación, no la dificultad: el nivel sigue decidiendo el lenguaje.
      </p>

      <div className="paper-parts">
        {(parts?.generatable ?? []).map((entry) => (
          <label key={entry.part} className="checkbox">
            <input
              type="checkbox"
              checked={selected.includes(entry.part)}
              onChange={() => toggle(entry.part)}
            />
            <span>
              Parte {entry.part} · {entry.name} ({entry.item_count} preguntas)
            </span>
          </label>
        ))}
      </div>

      {(parts?.skipped.length ?? 0) > 0 && (
        <div className="paper-skipped">
          {parts?.skipped.map((entry) => (
            <p key={entry.part} className="muted">
              <Badge tone="warning">No generada</Badge> Parte {entry.part} · {entry.name}:{" "}
              {entry.reason}
            </p>
          ))}
        </div>
      )}

      <div className="grid-2">
        <label className="field">
          <span>Reproducciones permitidas</span>
          <select value={playLimit} onChange={(event) => setPlayLimit(Number(event.target.value))}>
            {[1, 2, 3].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <div className="field">
          <span>Tamaño del examen</span>
          <p className="muted" style={{ margin: 0 }}>
            {selected.length} {selected.length === 1 ? "parte" : "partes"} · {totalItems} preguntas
          </p>
        </div>
      </div>

      <div className="exercise-actions">
        <span className="muted">
          Cada parte es una llamada al modelo, así que tarda unos segundos por parte.
        </span>
        <button
          type="button"
          className="button"
          onClick={() => void generate()}
          disabled={busy || selected.length === 0}
        >
          {busy ? "Escribiendo el examen…" : "Generar examen"}
        </button>
      </div>

      {paper && (
        <div className="paper-result">
          <div className="exercise-intro__meta">
            <Badge tone="success">{paper.created} {paper.created === 1 ? "parte creada" : "partes creadas"}</Badge>
            {paper.failed > 0 && <Badge tone="danger">{paper.failed} {paper.failed === 1 ? "fallida" : "fallidas"}</Badge>}
            {paper.skipped > 0 && <Badge tone="warning">{paper.skipped} {paper.skipped === 1 ? "omitida" : "omitidas"}</Badge>}
            <span className="muted">{paper.title}</span>
          </div>
          <ul>
            {paper.parts.map((entry) => (
              <li key={entry.part}>
                <Badge tone={STATUS_TONE[entry.status] ?? "neutral"}>{entry.status}</Badge> Part{" "}
                {entry.part} · {entry.name}
                {entry.reason ? ` — ${entry.reason}` : ""}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
