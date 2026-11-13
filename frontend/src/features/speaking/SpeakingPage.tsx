import { useEffect, useRef, useState } from "react";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader, StatCard } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import type { SpeakingSubmission, SpeakingTask } from "../../types";
import { categoryLabel, criterionLabel, formatDate, percent } from "../../utils/format";

const TREND_LABELS: Record<string, string> = {
  improving: "Mejorando",
  declining: "Empeorando",
  stable: "Estable",
  insufficient_data: "Datos insuficientes",
};

const SpeechRecognitionCtor: (new () => any) | undefined =
  typeof window !== "undefined"
    ? ((window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition)
    : undefined;

function formatClock(seconds: number): string {
  const minutes = Math.floor(Math.max(0, seconds) / 60)
    .toString()
    .padStart(2, "0");
  const rest = Math.floor(Math.max(0, seconds) % 60)
    .toString()
    .padStart(2, "0");
  return `${minutes}:${rest}`;
}

function countWords(text: string): number {
  const matches = text.match(/[A-Za-z][A-Za-z'’-]*/g);
  return matches ? matches.length : 0;
}

function bandTone(band: number | null): "success" | "warning" | "danger" | "neutral" {
  if (band === null) return "neutral";
  if (band >= 4) return "success";
  if (band >= 3) return "warning";
  return "danger";
}

type Phase = "idle" | "preparing" | "recording" | "review";

export function SpeakingPage() {
  const { level } = useLevel();
  const tasksState = useAsync(() => api.speakingTasks(level), [level]);
  const submissionsState = useAsync(() => api.speakingSubmissions(level), [level]);
  const statsState = useAsync(() => api.speakingStats(level), [level]);

  const [task, setTask] = useState<SpeakingTask | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [prepLeft, setPrepLeft] = useState(0);
  const [recordLeft, setRecordLeft] = useState(0);
  const [manualDuration, setManualDuration] = useState(60);
  const [recorded, setRecorded] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [source, setSource] = useState<"MANUAL" | "BROWSER">("MANUAL");
  const [listening, setListening] = useState(false);
  const [consent, setConsent] = useState(false);
  const [result, setResult] = useState<SpeakingSubmission | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<Blob | null>(null);
  const recognitionRef = useRef<any>(null);
  const finalTranscriptRef = useRef("");
  const recordingStartRef = useRef<number>(0);

  const words = countWords(transcript);

  useEffect(() => {
    return () => {
      streamRef.current?.getTracks().forEach((track) => track.stop());
      recognitionRef.current?.stop?.();
    };
  }, []);

  useEffect(() => {
    if (phase !== "preparing") return;
    if (prepLeft <= 0) return;
    const handle = window.setInterval(() => setPrepLeft((value) => value - 1), 1000);
    return () => window.clearInterval(handle);
  }, [phase, prepLeft]);

  useEffect(() => {
    if (phase !== "recording") return;
    const handle = window.setInterval(() => {
      setRecordLeft((value) => Math.max(0, value - 1));
    }, 1000);
    return () => window.clearInterval(handle);
  }, [phase]);

  function reset() {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    recorderRef.current = null;
    chunksRef.current = [];
    audioRef.current = null;
    recognitionRef.current?.stop?.();
    recognitionRef.current = null;
    finalTranscriptRef.current = "";
    setTask(null);
    setPhase("idle");
    setTranscript("");
    setPrepLeft(0);
    setRecordLeft(0);
    setRecorded(false);
    setResult(null);
    setError(null);
    setListening(false);
    setSource("MANUAL");
  }

  function chooseTask(entry: SpeakingTask) {
    reset();
    setTask(entry);
    setPhase("preparing");
    setPrepLeft(entry.preparation_seconds);
    setManualDuration(entry.speaking_seconds);
  }

  async function ensureMicrophone(): Promise<MediaStream> {
    if (streamRef.current) return streamRef.current;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    streamRef.current = stream;
    return stream;
  }

  function startRecognition() {
    if (!SpeechRecognitionCtor) return;
    const recognition = new SpeechRecognitionCtor();
    recognition.lang = "en-GB";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.onresult = (event: any) => {
      let interim = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const chunk = event.results[index][0].transcript;
        if (event.results[index].isFinal) {
          finalTranscriptRef.current += chunk + " ";
        } else {
          interim += chunk;
        }
      }
      setTranscript((finalTranscriptRef.current + interim).trim());
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    recognition.start();
    recognitionRef.current = recognition;
    setListening(true);
    setSource("BROWSER");
  }

  async function startRecording() {
    if (!task) return;
    setError(null);
    try {
      const stream = await ensureMicrophone();
      const mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "";
      const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onstop = () => {
        audioRef.current = new Blob(chunksRef.current, { type: mime || "audio/webm" });
      };
      recorder.start();
      recorderRef.current = recorder;
      recordingStartRef.current = Date.now();
      setRecorded(true);
      setRecordLeft(task.speaking_seconds);
      setPhase("recording");
      startRecognition();
    } catch (caught) {
      setError(
        caught instanceof Error
          ? `Microphone unavailable: ${caught.message}. You can still type a transcript.`
          : "Micrófono no disponible. Aun así puedes escribir la transcripción.",
      );
      setPhase("review");
    }
  }

  function stopRecording() {
    recorderRef.current?.stop();
    recorderRef.current = null;
    recognitionRef.current?.stop?.();
    recognitionRef.current = null;
    setListening(false);
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setPhase("review");
    if (!transcript) {
      setTranscript(finalTranscriptRef.current.trim());
    }
  }

  async function submit() {
    if (!task) return;
    setBusy(true);
    setError(null);
    try {
      // Use the measured recording length when there is one, otherwise the
      // duration the learner reports. Never compute it from an unset start time.
      const duration = recorded
        ? Math.max(1, Math.round((Date.now() - recordingStartRef.current) / 1000))
        : Math.max(1, Math.round(manualDuration));
      const submission = await api.submitSpeaking({
        task_id: task.id,
        transcript,
        duration_seconds: duration,
        transcript_source: source,
        audio_consent: consent,
        audio: consent ? audioRef.current : null,
      });
      setResult(submission);
      submissionsState.reload();
      statsState.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo evaluar tu respuesta");
    } finally {
      setBusy(false);
    }
  }

  async function removeSubmission(id: string) {
    setBusy(true);
    try {
      await api.deleteSpeakingSubmission(id);
      submissionsState.reload();
      statsState.reload();
      if (result?.id === id) setResult(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo borrar la grabación");
    } finally {
      setBusy(false);
    }
  }

  async function removeAllAudio() {
    setBusy(true);
    try {
      await api.deleteSpeakingAudio();
      submissionsState.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudieron borrar las grabaciones");
    } finally {
      setBusy(false);
    }
  }

  const tasks = tasksState.data ?? [];
  const submissions = submissionsState.data ?? [];
  const stats = statsState.data;

  if (tasksState.loading && !tasksState.data) return <Loading label="Cargando las tareas de speaking…" />;
  if (tasksState.error) return <ErrorPanel message={tasksState.error} onRetry={tasksState.reload} />;

  return (
    <div className="stack">
      <PageHeader
        title="Speaking"
        subtitle={`Tareas de speaking de ${level} con grabación propia y feedback basado en la transcripción. La pronunciación no se evalúa automáticamente.`}
        actions={
          task ? (
            <button type="button" className="button button--secondary" onClick={reset}>
              Volver a las tareas
            </button>
          ) : submissions.some((entry) => entry.has_audio) ? (
            <button
              type="button"
              className="button button--secondary"
              onClick={() => void removeAllAudio()}
              disabled={busy}
            >
              Borrar las grabaciones guardadas
            </button>
          ) : undefined
        }
      />

      {error && <ErrorPanel message={error} />}
      {!SpeechRecognitionCtor && (
        <p className="notice notice--warning">
          Este navegador no tiene reconocimiento de voz, así que tendrás que escribir lo que has
          dicho. La grabación funciona igual, pero el audio no se transcribe automáticamente.
        </p>
      )}

      {stats && stats.submissions > 0 && (
        <section className="stat-grid" aria-label="Resumen de speaking">
          <StatCard label="Intentos" value={stats.submissions} helper={`${stats.recorded} con audio`} />
          <StatCard
            label="Última banda"
            value={stats.latest_band ? `${stats.latest_band}/5` : "—"}
            helper={stats.first_band ? `first ${stats.first_band}/5` : undefined}
          />
          <StatCard
            label="Trend"
            value={TREND_LABELS[stats.trend] ?? categoryLabel(stats.trend)}
            helper={stats.delta !== undefined ? `${stats.delta >= 0 ? "+" : ""}${stats.delta}` : undefined}
          />
          <StatCard label="Ritmo de habla" value={`${stats.average_wpm}`} helper="palabras por minuto" />
        </section>
      )}

      {!task && (
        <>
          <section className="panel">
            <div className="panel__header">
              <div>
                <h2>Tareas</h2>
                <p>Lee las consignas, prepárate y graba tu respuesta.</p>
              </div>
              <Badge tone="neutral">{tasks.length} tasks</Badge>
            </div>
            {tasks.length === 0 ? (
              <EmptyState title="No hay tareas de speaking para este nivel" />
            ) : (
              <div className="topic-grid">
                {tasks.map((entry) => (
                  <article key={entry.id} className="topic-card topic-card--static">
                    <div className="topic-card__top">
                      <Badge tone="info">{categoryLabel(entry.task_type)}</Badge>
                      <span className="muted">Part {entry.part}</span>
                    </div>
                    <h3>{entry.title}</h3>
                    <p>{entry.instructions}</p>
                    <div className="chip-row">
                      {entry.prompts.slice(0, 3).map((prompt) => (
                        <span key={prompt} className="chip chip--static">
                          {prompt}
                        </span>
                      ))}
                    </div>
                    <div className="topic-card__footer">
                      <span className="muted">
                        {entry.preparation_seconds}s prep · {entry.speaking_seconds}s speaking
                      </span>
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => chooseTask(entry)}
                      >
                        Start
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          <div className="columns">
            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Tus intentos</h2>
                  <p>Se guardan las transcripciones y el feedback; el audio solo si lo has autorizado.</p>
                </div>
              </div>
              {submissionsState.loading && !submissionsState.data ? (
                <Loading label="Cargando los intentos…" />
              ) : submissions.length === 0 ? (
                <EmptyState title="Todavía no has grabado nada">Elige una tarea arriba para empezar.</EmptyState>
              ) : (
                <ul className="attempt-list">
                  {submissions.map((entry) => (
                    <li key={entry.id} className="attempt-item">
                      <div className="attempt-item__body">
                        <div className="attempt-item__head">
                          <strong>{entry.task_title}</strong>
                          <span className="muted">
                            {Math.round(entry.duration_seconds)}s · {entry.word_count} words ·{" "}
                            {formatDate(entry.created_at)}
                          </span>
                        </div>
                        <p>{entry.transcript.slice(0, 140)}…</p>
                        <div className="chip-row">
                          {entry.evaluation && (
                            <Badge tone={bandTone(entry.evaluation.overall.band)}>
                              Band {entry.evaluation.overall.band}/5
                            </Badge>
                          )}
                          <Badge tone="neutral">
                            {entry.has_audio ? "Audio guardado" : "Audio no guardado"}
                          </Badge>
                          <button
                            type="button"
                            className="button button--small button--secondary"
                            onClick={() => {
                              setResult(entry);
                              setTask(null);
                            }}
                          >
                            Open
                          </button>
                          <button
                            type="button"
                            className="button button--small button--danger"
                            onClick={() => void removeSubmission(entry.id)}
                            disabled={busy}
                          >
                            Delete
                          </button>
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Banda media por criterio</h2>
                  <p>La pronunciación queda fuera porque no se mide.</p>
                </div>
              </div>
              {stats && stats.criteria.length > 0 ? (
                <ul className="bar-list">
                  {stats.criteria.map((row) => (
                    <li key={row.criterion}>
                      <div className="bar-list__head">
                        <span>{row.criterion}</span>
                        <span className="muted">
                          {row.average_band}/5 · {row.samples} samples
                        </span>
                      </div>
                      <div className="meter">
                        <div className="meter__fill" style={{ width: percent(row.average_band / 5) }} />
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <EmptyState title="Todavía no hay criterios medidos" />
              )}
            </section>
          </div>
        </>
      )}

      {task && !result && (
        <>
          <section className="panel">
            <div className="exercise-intro__meta">
              <Badge tone="info">{categoryLabel(task.task_type)}</Badge>
              <span className="muted">
                Part {task.part} · {task.preparation_seconds}s preparation · {task.speaking_seconds}
                s speaking
              </span>
            </div>
            <h2>{task.title}</h2>
            <p className="instructions">{task.instructions}</p>
            <ul className="prompt-list">
              {task.prompts.map((prompt) => (
                <li key={prompt}>{prompt}</li>
              ))}
            </ul>
          </section>

          {phase === "preparing" && (
            <section className="panel panel--accent">
              <h2>Preparación: {formatClock(prepLeft)}</h2>
              <p>Toma notas mentalmente. La grabación empieza al acabar el tiempo o cuando tú quieras.</p>
              <div className="button-row">
                <button type="button" className="button" onClick={() => void startRecording()}>
                  Empezar a hablar ya
                </button>
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => setPhase("review")}
                >
                  Skip recording
                </button>
              </div>
            </section>
          )}

          {phase === "preparing" && prepLeft === 0 && (
            <p className="notice">Se ha acabado el tiempo de preparación. Empieza a grabar cuando quieras.</p>
          )}

          {phase === "recording" && (
            <section className="panel panel--accent">
              <h2>Recording: {formatClock(recordLeft)}</h2>
              <p className="recording-status">
                <span className="recording-dot" aria-hidden="true" /> Recording
                {listening ? " and transcribing in the browser" : ""}
              </p>
              {transcript && <p className="recording-live">{transcript.slice(-160)}</p>}
              <div className="button-row">
                <button type="button" className="button" onClick={stopRecording}>
                  Stop recording
                </button>
              </div>
            </section>
          )}

          {phase === "review" && (
            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Transcripción</h2>
                  <p>
                    {source === "BROWSER"
                      ? "Transcrito por tu navegador. Corrige los errores antes de enviar."
                      : "Escribe lo que has dicho, o vuelve a grabar si tu navegador permite transcribir."}
                  </p>
                </div>
                <Badge tone="neutral">{words} words</Badge>
              </div>
              <label className="field field--grow">
                <span>Transcripción de tu respuesta</span>
                <textarea
                  className="writing-editor writing-editor--short"
                  rows={10}
                  value={transcript}
                  placeholder="Escribe lo que has dicho, con la mayor exactitud posible."
                  onChange={(event) => {
                    setTranscript(event.target.value);
                    setSource("MANUAL");
                  }}
                />
              </label>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(event) => setConsent(event.target.checked)}
                />
                <span>
                  Store the recording on this device so I can listen to it again. Without consent the
                  audio is discarded and only the transcript is kept.
                </span>
              </label>
              {!recorded && (
                <label className="field">
                  <span>Tiempo de habla aproximado (segundos)</span>
                  <input
                    type="number"
                    min={5}
                    max={600}
                    value={manualDuration}
                    onChange={(event) => setManualDuration(Number(event.target.value) || 0)}
                  />
                </label>
              )}
              <div className="button-row">
                <button type="button" className="button" onClick={() => void submit()} disabled={busy}>
                  {busy ? "Analizando…" : "Enviar para feedback"}
                </button>
                <button
                  type="button"
                  className="button button--secondary"
                  onClick={() => void startRecording()}
                  disabled={busy}
                >
                  Record again
                </button>
              </div>
              <p className="muted">
                Pronunciation cannot be assessed from a transcript, so no pronunciation band is
                given. Feedback is indicative and is not an official Cambridge score.
              </p>
            </section>
          )}
        </>
      )}

      {result && result.evaluation && (
        <>
          <section className="panel">
            <div className="panel__header">
              <div>
                <h2>{result.task_title}</h2>
                <p className="muted">
                  {Math.round(result.duration_seconds)}s · {result.word_count} words ·{" "}
                  {result.transcript_source === "BROWSER" ? "browser transcript" : "typed transcript"}
                </p>
              </div>
              <Badge tone={bandTone(result.evaluation.overall.band)}>
                Indicative band {result.evaluation.overall.band}/5
              </Badge>
            </div>
            <p>{result.evaluation.overall.summary}</p>
            <p className="muted">{result.evaluation.overall.disclaimer}</p>
            <div className="button-row">
              <button type="button" className="button button--small" onClick={reset}>
                Try another task
              </button>
              {result.has_audio && (
                <button
                  type="button"
                  className="button button--small button--danger"
                  onClick={() => void removeSubmission(result.id)}
                  disabled={busy}
                >
                  Borrar esta grabación
                </button>
              )}
            </div>
          </section>

          <div className="writing-criteria">
            {result.evaluation.criteria.map((criterion) => (
              <section key={criterion.criterion} className="panel">
                <div className="panel__header">
                  <div>
                    <h2>{criterionLabel(criterion.criterion)}</h2>
                    <p className="muted">{criterion.label}</p>
                  </div>
                  {criterion.band === null ? (
                    <Badge tone="neutral">No evaluado</Badge>
                  ) : (
                    <Badge tone={bandTone(criterion.band)}>{criterion.band}/5</Badge>
                  )}
                </div>
                {criterion.band !== null && (
                  <div className="meter">
                    <div className="meter__fill" style={{ width: percent(criterion.band / 5) }} />
                  </div>
                )}
                <p>{criterion.comment}</p>
                {criterion.evidence.length > 0 && (
                  <blockquote className="writing-evidence">
                    {criterion.evidence.map((quote, index) => (
                      <span key={`${criterion.criterion}-${index}`}>“{quote}”</span>
                    ))}
                  </blockquote>
                )}
              </section>
            ))}
          </div>

          <section className="panel">
            <h2>Estadísticas medidas</h2>
            <dl className="facts">
              <div>
                <dt>Ritmo de habla</dt>
                <dd>{result.evaluation.statistics.words_per_minute} wpm</dd>
              </div>
              <div>
                <dt>Muletillas</dt>
                <dd>{result.evaluation.statistics.filler_total}</dd>
              </div>
              <div>
                <dt>Diversidad léxica</dt>
                <dd>{result.evaluation.statistics.lexical_diversity}</dd>
              </div>
              <div>
                <dt>Oración media</dt>
                <dd>{result.evaluation.statistics.average_sentence_words} words</dd>
              </div>
              <div>
                <dt>Marcadores del discurso</dt>
                <dd>{result.evaluation.statistics.discourse_markers.join(", ") || "—"}</dd>
              </div>
              <div>
                <dt>Audio guardado</dt>
                <dd>{result.has_audio ? "Sí, en este dispositivo" : "No"}</dd>
              </div>
            </dl>
            <h3>Your transcript</h3>
            <div className="writing-text">{result.transcript}</div>
          </section>
        </>
      )}
    </div>
  );
}
