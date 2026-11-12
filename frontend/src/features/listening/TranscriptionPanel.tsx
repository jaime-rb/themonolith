import { useEffect, useRef, useState } from "react";
import { Badge, ErrorPanel } from "../../components/ui";
import { api } from "../../services/api";
import type {
  ListeningPaper,
  ListeningPart,
  ListeningTask,
  TranscriptionInfo,
  TranscriptionJob,
} from "../../types";

const STATUS_TONE: Record<TranscriptionJob["status"], "neutral" | "info" | "success" | "danger" | "warning"> = {
  PENDING: "neutral",
  RUNNING: "info",
  READY: "success",
  FAILED: "danger",
  CANCELLED: "warning",
};

const STATUS_LABEL: Record<TranscriptionJob["status"], string> = {
  PENDING: "Queued",
  RUNNING: "Transcribing",
  READY: "Ready",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(seconds: number | null): string {
  if (!seconds) return "—";
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60).toString().padStart(2, "0");
  return `${minutes}:${rest}`;
}

interface Props {
  level: string;
  parts: ListeningPart[];
  onCreated: (task: ListeningTask) => void;
  onPaper: (paper: ListeningPaper) => void;
  onClose: () => void;
}

/**
 * Two-step authoring flow.
 *
 * Step 1 uploads audio and lets the local queue transcribe it. Step 2 turns the
 * reviewed transcript into questions. They are separate requests on purpose:
 * transcription errors should be fixed before they become wrong questions.
 */
export function TranscriptionPanel({ level, parts, onCreated, onPaper, onClose }: Props) {
  const [info, setInfo] = useState<TranscriptionInfo | null>(null);
  const [job, setJob] = useState<TranscriptionJob | null>(null);
  const [jobs, setJobs] = useState<TranscriptionJob[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [language, setLanguage] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Step 2
  const [transcript, setTranscript] = useState("");
  const [savingText, setSavingText] = useState(false);
  const [selectedPart, setSelectedPart] = useState<number | null>(null);
  const [title, setTitle] = useState("");
  const [playLimit, setPlayLimit] = useState(2);
  const [generating, setGenerating] = useState(false);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [wholePaper, setWholePaper] = useState(false);
  const pollRef = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    void api
      .transcriptionInfo()
      .then((value) => active && setInfo(value))
      .catch(() => undefined);
    void api
      .transcriptions(5)
      .then((value) => active && setJobs(value))
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!job || job.status === "READY" || job.status === "FAILED" || job.status === "CANCELLED") {
      return;
    }
    // Poll the queue row. Transcription runs locally, so this normally takes
    // seconds and the request is cheap.
    const handle = window.setInterval(async () => {
      try {
        const fresh = await api.transcription(job.id);
        setJob(fresh);
        if (fresh.status === "READY") setTranscript(fresh.transcript ?? "");
      } catch {
        // Keep the last known state; the next tick retries.
      }
    }, 1500);
    pollRef.current = handle;
    return () => window.clearInterval(handle);
  }, [job]);

  async function upload() {
    if (!file) {
      setError("Choose an audio file first.");
      return;
    }
    setUploading(true);
    setError(null);
    try {
      const form = new FormData();
      form.set("audio", file);
      if (language) form.set("language", language);
      const created = await api.uploadTranscription(form);
      setJob(created);
      setTranscript("");
      setGenerateError(null);
      setJobs((previous) => [created, ...previous].slice(0, 5));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not queue the file");
    } finally {
      setUploading(false);
    }
  }

  async function retry(jobId: string) {
    setError(null);
    try {
      const fresh = await api.retryTranscription(jobId);
      setJob(fresh);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not retry");
    }
  }

  async function saveTranscript() {
    if (!job) return;
    setSavingText(true);
    setError(null);
    try {
      const updated = await api.editTranscription(job.id, transcript);
      setJob(updated);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save the transcript");
    } finally {
      setSavingText(false);
    }
  }

  async function generate() {
    if (!job) return;
    if (!wholePaper && !selectedPart) {
      setGenerateError("Choose the part of the exam you want to practise.");
      return;
    }
    setGenerating(true);
    setGenerateError(null);
    try {
      if (wholePaper) {
        const form = new FormData();
        form.set("level", level);
        form.set("play_limit", String(playLimit));
        if (title.trim()) form.set("title", title.trim());
        const paper = await api.generatePaperFromTranscription(job.id, form);
        onPaper(paper);
        return;
      }

      const form = new FormData();
      form.set("level", level);
      form.set("part", String(selectedPart));
      form.set("play_limit", String(playLimit));
      if (title.trim()) form.set("title", title.trim());
      const created = await api.generateFromTranscription(job.id, form);
      onCreated(created);
    } catch (caught) {
      setGenerateError(
        caught instanceof Error ? caught.message : "Could not generate the questions",
      );
    } finally {
      setGenerating(false);
    }
  }

  const part = parts.find((entry) => entry.part === selectedPart) ?? null;
  const words = transcript.trim() ? transcript.trim().split(/\s+/).length : 0;
  const minWords = info?.min_transcript_words ?? 80;
  const busy = job?.status === "PENDING" || job?.status === "RUNNING";

  return (
    <div className="creator">
      <div className="panel__header">
        <div>
          <h3>Transcribe your recording</h3>
          <p className="muted">
            Speech recognition runs on this machine with faster-whisper
            {info ? ` (${info.model_size}, ${info.device})` : ""}. No audio leaves your computer.
            Transcription and question generation are separate steps.
          </p>
        </div>
        <button type="button" className="button button--secondary button--small" onClick={onClose}>
          Close
        </button>
      </div>

      {error && <ErrorPanel message={error} />}

      <div className="grid-2">
        <label className="field">
          <span>Audio file</span>
          <input
            type="file"
            accept="audio/*,.mp3,.m4a,.ogg,.wav,.webm"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
        </label>
        <label className="field">
          <span>Spoken language</span>
          <select value={language} onChange={(event) => setLanguage(event.target.value)}>
            <option value="">Detect automatically</option>
            {(info?.languages ?? ["en"]).map((code) => (
              <option key={code} value={code}>
                {code.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="exercise-actions">
        <span className="muted">
          {file ? `${file.name} · ${formatBytes(file.size)}` : "Up to 100 MB per file."}
        </span>
        <button type="button" className="button" onClick={() => void upload()} disabled={uploading || !file}>
          {uploading ? "Queueing…" : "Queue transcription"}
        </button>
      </div>

      {job && (
        <div className="transcription-state">
          <div className="exercise-intro__meta">
            <Badge tone={STATUS_TONE[job.status]}>{STATUS_LABEL[job.status]}</Badge>
            <span className="muted">
              {job.original_name} · {formatDuration(job.duration_seconds)} · {job.word_count} words
              {job.language ? ` · ${job.language.toUpperCase()}` : ""}
            </span>
            {busy && <span className="muted">{Math.round(job.progress * 100)}%</span>}
          </div>

          {busy && (
            <div className="progress-bar" role="progressbar" aria-valuenow={Math.round(job.progress * 100)}>
              <span style={{ width: `${Math.max(4, Math.round(job.progress * 100))}%` }} />
            </div>
          )}

          {job.status === "FAILED" && (
            <>
              <ErrorPanel message={job.error ?? "Transcription failed."} />
              <button
                type="button"
                className="button button--secondary button--small"
                onClick={() => void retry(job.id)}
              >
                Retry
              </button>
            </>
          )}

          {job.status === "READY" && (
            <>
              <label className="field">
                <span>Transcript ({words} words, {minWords} minimum)</span>
                <textarea
                  rows={10}
                  value={transcript}
                  onChange={(event) => setTranscript(event.target.value)}
                  onBlur={() => void saveTranscript()}
                />
              </label>
              <p className="muted">
                Fix anything the recogniser got wrong before generating questions, otherwise the
                mistakes become wrong answer keys. Saving marks the transcript as edited.
                {savingText ? " Saving…" : ""}
              </p>

              {generateError && <ErrorPanel message={generateError} />}

              <div className="grid-2">
                <label className="field">
                  <span>Exam part</span>
                  <select
                    value={selectedPart ?? ""}
                    disabled={wholePaper}
                    onChange={(event) =>
                      setSelectedPart(event.target.value ? Number(event.target.value) : null)
                    }
                  >
                    <option value="">Select a part…</option>
                    {parts.map((entry) => (
                      <option key={entry.part} value={entry.part}>
                        Part {entry.part} · {entry.name} ({entry.item_count} questions)
                      </option>
                    ))}
                  </select>
                </label>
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
              </div>

              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={wholePaper}
                  onChange={(event) => setWholePaper(event.target.checked)}
                />
                <span>
                  Build the whole paper: every part that can be generated, from this same
                  transcript
                </span>
              </label>

              <label className="field">
                <span>Title (optional)</span>
                <input
                  type="text"
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder={job.original_name}
                />
              </label>

              {part && !wholePaper && (
                <p className="muted">
                  {part.name}: {part.item_count} questions · {part.instructions}
                </p>
              )}

              <div className="exercise-actions">
                <span className="muted">The questions are validated before they are stored.</span>
                <button
                  type="button"
                  className="button"
                  onClick={() => void generate()}
                  disabled={generating || (!wholePaper && !selectedPart) || words < minWords}
                >
                  {generating
                    ? "Writing questions…"
                    : wholePaper
                      ? "Generate every part"
                      : "Generate questions"}
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {jobs.length > 1 && (
        <details className="muted">
          <summary>Recent jobs ({jobs.length})</summary>
          <ul>
            {jobs.map((entry) => (
              <li key={entry.id}>
                {entry.original_name} · {STATUS_LABEL[entry.status]} · {entry.word_count} words
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
