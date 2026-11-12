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
      setError("Select at least one part.");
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
      setError(caught instanceof Error ? caught.message : "Could not generate the paper");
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
          <h3>Generate a full listening paper</h3>
          <p className="muted">
            The model writes an original script for each part and the questions about it. Nothing is
            copied from published exams, and no audio is required: your browser reads the script
            aloud.
          </p>
        </div>
        <button type="button" className="button button--secondary button--small" onClick={onClose}>
          Close
        </button>
      </div>

      {error && <ErrorPanel message={error} />}

      <label className="field">
        <span>Theme (optional)</span>
        <input
          type="text"
          value={theme}
          onChange={(event) => setTheme(event.target.value)}
          placeholder="e.g. urban transport, a job interview, climate adaptation"
        />
      </label>
      <p className="muted">
        Leave it empty and the model chooses a plausible exam-style subject. The theme steers the
        situation, not the difficulty: the level still decides the language.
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
              Part {entry.part} · {entry.name} ({entry.item_count} questions)
            </span>
          </label>
        ))}
      </div>

      {(parts?.skipped.length ?? 0) > 0 && (
        <div className="paper-skipped">
          {parts?.skipped.map((entry) => (
            <p key={entry.part} className="muted">
              <Badge tone="warning">Not generated</Badge> Part {entry.part} · {entry.name}:{" "}
              {entry.reason}
            </p>
          ))}
        </div>
      )}

      <div className="grid-2">
        <label className="field">
          <span>Plays allowed</span>
          <select value={playLimit} onChange={(event) => setPlayLimit(Number(event.target.value))}>
            {[1, 2, 3].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <div className="field">
          <span>Paper size</span>
          <p className="muted" style={{ margin: 0 }}>
            {selected.length} part(s) · {totalItems} questions
          </p>
        </div>
      </div>

      <div className="exercise-actions">
        <span className="muted">
          Each part is one model call, so this takes a few seconds per part.
        </span>
        <button
          type="button"
          className="button"
          onClick={() => void generate()}
          disabled={busy || selected.length === 0}
        >
          {busy ? "Writing the paper…" : "Generate paper"}
        </button>
      </div>

      {paper && (
        <div className="paper-result">
          <div className="exercise-intro__meta">
            <Badge tone="success">{paper.created} part(s) created</Badge>
            {paper.failed > 0 && <Badge tone="danger">{paper.failed} failed</Badge>}
            {paper.skipped > 0 && <Badge tone="warning">{paper.skipped} skipped</Badge>}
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
