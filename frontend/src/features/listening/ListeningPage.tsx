import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import { playOutcome } from "../../services/sound";
import type {
  ListeningPaper,
  ListeningPlayback,
  ListeningTask,
  SubmissionResult,
} from "../../types";
import { categoryLabel, exerciseLabel } from "../../utils/format";
import { AutoPaperPanel } from "./AutoPaperPanel";
import { TranscriptionPanel } from "./TranscriptionPanel";

const LETTERS = "ABCDEFGH";

/**
 * Audio playback.
 *
 * Two modes coexist:
 * - A task with a real recording is streamed by the backend through a
 *   tokenised URL, so the play limit is counted server-side and the transcript
 *   is never shipped early.
 * - A task without a recording carries a script, which the browser speaks with
 *   SpeechSynthesis. The UI says so explicitly.
 */
function useSynthesis() {
  const [speaking, setSpeaking] = useState(false);
  const cancelRef = useRef<(() => void) | null>(null);

  const supported =
    typeof window !== "undefined" && "speechSynthesis" in window;

  function stop() {
    if (!supported) return;
    window.speechSynthesis.cancel();
    cancelRef.current?.();
    cancelRef.current = null;
    setSpeaking(false);
  }

  function play(script: string, voiceHint: string | null, onEnd: () => void) {
    if (!supported) return;
    stop();
    const utterance = new SpeechSynthesisUtterance(script);
    const voices = window.speechSynthesis.getVoices();
    const preferred =
      voices.find((voice) => voice.lang === voiceHint) ??
      voices.find((voice) => voice.lang.startsWith("en-GB")) ??
      voices.find((voice) => voice.lang.startsWith("en"));
    if (preferred) utterance.voice = preferred;
    // Exam scripts are read slightly below conversational speed.
    utterance.rate = 0.95;
    utterance.onend = () => {
      setSpeaking(false);
      onEnd();
    };
    utterance.onerror = () => {
      setSpeaking(false);
      onEnd();
    };
    cancelRef.current = () => {
      window.speechSynthesis.cancel();
    };
    setSpeaking(true);
    window.speechSynthesis.speak(utterance);
  }

  useEffect(() => stop, []);

  return { supported, speaking, play, stop };
}

function formatTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, "0");
  const rest = Math.floor(seconds % 60).toString().padStart(2, "0");
  return `${minutes}:${rest}`;
}

export function ListeningPage() {
  const { level } = useLevel();
  const tasksState = useAsync(() => api.listeningTasks(level), [level]);
  const partsState = useAsync(() => api.listeningParts(level), [level]);

  const [task, setTask] = useState<ListeningTask | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<SubmissionResult | null>(null);
  const [playsUsed, setPlaysUsed] = useState(0);
  const [playsLeft, setPlaysLeft] = useState<number | null>(null);
  const [unlimited, setUnlimited] = useState(false);
  const [examMode, setExamMode] = useState(true);
  const [elapsed, setElapsed] = useState(0);
  const [busy, setBusy] = useState(false);
  const [playBusy, setPlayBusy] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [audioSrc, setAudioSrc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const synthesis = useSynthesis();

  // --- Create a task from a recording the learner provides -----------------
  const [creatorOpen, setCreatorOpen] = useState(false);
  const [transcribeOpen, setTranscribeOpen] = useState(false);
  const [autoPaperOpen, setAutoPaperOpen] = useState(false);
  const [lastPaper, setLastPaper] = useState<ListeningPaper | null>(null);
  const [selectedPart, setSelectedPart] = useState<number | null>(null);
  const [creatorTranscript, setCreatorTranscript] = useState("");
  const [creatorTitle, setCreatorTitle] = useState("");
  const [creatorPlayLimit, setCreatorPlayLimit] = useState(2);
  const [creatorFile, setCreatorFile] = useState<File | null>(null);
  const [creating, setCreating] = useState(false);
  const [creatorError, setCreatorError] = useState<string | null>(null);

  function applyPlayback(playback: ListeningPlayback) {
    setPlaysUsed(playback.plays_used);
    setPlaysLeft(playback.plays_left);
    setUnlimited(playback.unlimited);
  }

  useEffect(() => {
    if (!audioSrc) return;
    const element = audioRef.current;
    if (!element) return;
    element.currentTime = 0;
    void element
      .play()
      .then(() => setPlaying(true))
      .catch(() => {
        setPlaying(false);
        setError("El navegador ha bloqueado la reproducción. Pulsa play otra vez para empezar el audio.");
      });
  }, [audioSrc]);

  useEffect(() => {
    if (!task || result) return;
    const handle = window.setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => window.clearInterval(handle);
  }, [task, result]);

  async function openTask(id: string) {
    setBusy(true);
    setError(null);
    setAnswers({});
    setResult(null);
    setPlaysUsed(0);
    setPlaysLeft(null);
    setUnlimited(false);
    setElapsed(0);
    setTranscript(null);
    setAudioSrc(null);
    try {
      const detail = await api.listeningTask(id);
      setTask(detail);
      setPlaysUsed(detail.plays_used);
      setPlaysLeft(detail.plays_left);
      setUnlimited(detail.playback_unlimited);
      if (detail.transcript) setTranscript(detail.transcript);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo abrir la tarea");
    } finally {
      setBusy(false);
    }
  }

  function stopAudio() {
    synthesis.stop();
    const element = audioRef.current;
    if (element) {
      element.pause();
      element.currentTime = 0;
    }
    setPlaying(false);
    setAudioSrc(null);
  }

  async function playAudio() {
    if (!task) return;
    setPlayBusy(true);
    setError(null);
    try {
      // The server decides whether this play is allowed and counts it. In
      // practice mode it grants a token without consuming the allowance.
      const playback = await api.listeningPlay(task.id, !examMode);
      applyPlayback(playback);

      if (playback.audio_available) {
        if (!playback.token) {
          setError("El servidor no devolvió un permiso de reproducción. Pulsa play otra vez.");
          return;
        }
        const url = api.listeningAudioUrl(task.id, playback.token);
        setAudioSrc(url);
        return;
      }

      if (task.script && synthesis.supported) {
        stopAudio();
        synthesis.play(task.script, task.voice_hint, () => undefined);
        return;
      }

      setError(
        "Este navegador no tiene síntesis de voz y esta tarea no incluye audio grabado.",
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo iniciar la reproducción");
    } finally {
      setPlayBusy(false);
    }
  }

  async function submit() {
    if (!task) return;
    setBusy(true);
    setError(null);
    stopAudio();
    try {
      const submission = await api.submitAttempts(
        task.id,
        task.items.map((item) => ({ item_id: item.id, answer: answers[item.id] ?? "" })),
      );
      setResult(submission);
      playOutcome(submission.results);
      setUnlimited(true);
      setPlaysLeft(null);
      const revealed = await api.listeningTranscript(task.id).catch(() => null);
      if (revealed) setTranscript(revealed.transcript);
      tasksState.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudieron enviar tus respuestas");
    } finally {
      setBusy(false);
    }
  }

  function closeTask() {
    stopAudio();
    setTask(null);
    setResult(null);
    setAnswers({});
    setTranscript(null);
    setPlaysLeft(null);
    setUnlimited(false);
    setError(null);
  }

  async function createTask() {
    if (!selectedPart) {
      setCreatorError("Elige la parte del examen que quieres practicar.");
      return;
    }
    setCreating(true);
    setCreatorError(null);
    try {
      const form = new FormData();
      form.set("level", level);
      form.set("part", String(selectedPart));
      form.set("transcript", creatorTranscript);
      form.set("play_limit", String(creatorPlayLimit));
      if (creatorTitle.trim()) form.set("title", creatorTitle.trim());
      if (creatorFile) form.set("audio", creatorFile);

      const created = await api.createListeningTask(form);
      setCreatorOpen(false);
      setCreatorTranscript("");
      setCreatorTitle("");
      setCreatorFile(null);
      tasksState.reload();
      setTask(created);
      setPlaysUsed(created.plays_used);
      setPlaysLeft(created.plays_left);
      setUnlimited(created.playback_unlimited);
    } catch (caught) {
      setCreatorError(
        caught instanceof Error ? caught.message : "No se pudo crear la tarea",
      );
    } finally {
      setCreating(false);
    }
  }

  async function removeTask(id: string) {
    setBusy(true);
    setError(null);
    try {
      await api.deleteListeningTask(id);
      tasksState.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "No se pudo borrar la tarea");
    } finally {
      setBusy(false);
    }
  }

  const allAnswered = Boolean(
    task && task.items.every((item) => (answers[item.id] ?? "").trim().length > 0),
  );
  const isPlaying = playing || synthesis.speaking;
  const canPlay = Boolean(task) && (unlimited || !examMode || (playsLeft ?? 0) > 0);

  if (tasksState.loading && !tasksState.data) return <Loading label="Cargando las tareas de listening…" />;
  if (tasksState.error) return <ErrorPanel message={tasksState.error} onRetry={tasksState.reload} />;

  const tasks = tasksState.data ?? [];
  const parts = partsState.data ?? [];
  const part = parts.find((entry) => entry.part === selectedPart) ?? null;
  const transcriptWords = creatorTranscript.trim()
    ? creatorTranscript.trim().split(/\s+/).length
    : 0;

  return (
    <div className="stack">
      <PageHeader
        title="Listening"
        subtitle={`Tareas de listening de ${level}. Las que tienen grabación las sirve el servidor; el resto las lee tu navegador en voz alta, para que el catálogo local siga funcionando.`}
        actions={
          task ? (
            <button type="button" className="button button--secondary" onClick={closeTask}>
              Volver a las tareas
            </button>
          ) : undefined
        }
      />

      {error && <ErrorPanel message={error} />}

      {!task && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Tareas</h2>
              <p>Elige una tarea, escucha y responde antes de revelar la transcripción.</p>
            </div>
            <div className="inline-actions">
              <Badge tone="neutral">{tasks.length} tareas</Badge>
              <button
                type="button"
                className="button button--secondary button--small"
                onClick={() => {
                  setAutoPaperOpen((open) => !open);
                  setTranscribeOpen(false);
                  setCreatorOpen(false);
                }}
              >
                {autoPaperOpen ? "Cancelar" : "Generar examen completo"}
              </button>
              <button
                type="button"
                className="button button--secondary button--small"
                onClick={() => {
                  setTranscribeOpen((open) => !open);
                  setCreatorOpen(false);
                  setAutoPaperOpen(false);
                }}
              >
                {transcribeOpen ? "Cancelar" : "Transcribir audio"}
              </button>
              <button
                type="button"
                className="button button--secondary button--small"
                onClick={() => {
                  setCreatorOpen((open) => !open);
                  setTranscribeOpen(false);
                  setAutoPaperOpen(false);
                  setCreatorError(null);
                }}
              >
                {creatorOpen ? "Cancelar" : "Añadir transcripción"}
              </button>
            </div>
          </div>

          {autoPaperOpen && (
            <AutoPaperPanel
              level={level}
              onClose={() => setAutoPaperOpen(false)}
              onCreated={(paper) => {
                setLastPaper(paper);
                tasksState.reload();
              }}
            />
          )}

          {lastPaper && (
            <div className="paper-summary">
              <div className="exercise-intro__meta">
                <Badge tone="success">{lastPaper.created} part(s) ready</Badge>
                {lastPaper.failed > 0 && <Badge tone="danger">{lastPaper.failed} failed</Badge>}
                {lastPaper.skipped > 0 && <Badge tone="warning">{lastPaper.skipped} skipped</Badge>}
                <span className="muted">{lastPaper.title}</span>
              </div>
              <ul>
                {lastPaper.parts
                  .filter((entry) => entry.status === "CREATED")
                  .map((entry) => {
                    const task = lastPaper.tasks.find((item) => item.id === entry.exercise_id);
                    return (
                      <li key={entry.part}>
                        Part {entry.part} · {entry.name}
                        {task && (
                          <>
                            {" — "}
                            <button
                              type="button"
                              className="text-link"
                              onClick={() => void openTask(task.id)}
                            >
                              {task.title}
                            </button>
                          </>
                        )}
                      </li>
                    );
                  })}
              </ul>
            </div>
          )}

          {transcribeOpen && (
            <TranscriptionPanel
              level={level}
              parts={parts}
              onClose={() => setTranscribeOpen(false)}
              onPaper={(paper) => {
                setLastPaper(paper);
                setTranscribeOpen(false);
                tasksState.reload();
              }}
              onCreated={(created) => {
                setTranscribeOpen(false);
                void openTask(created.id);
              }}
            />
          )}

          {creatorOpen && (
            <div className="creator">
              <p className="muted">
                Paste the transcript of your recording and pick the exam part. The part decides
                the task type and how many questions there are, so the practice matches the real
                paper. Audio is optional: without a file the browser reads the transcript aloud.
                This build cannot transcribe audio, so the text is required.
              </p>
              {creatorError && <ErrorPanel message={creatorError} />}
              <div className="grid-2">
                <label className="field">
                  <span>Parte del examen</span>
                  <select
                    value={selectedPart ?? ""}
                    onChange={(event) =>
                      setSelectedPart(event.target.value ? Number(event.target.value) : null)
                    }
                  >
                    <option value="">Elige una parte…</option>
                    {parts.map((entry) => (
                      <option key={entry.part} value={entry.part}>
                        Part {entry.part} · {entry.name} ({entry.item_count} questions)
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>Reproducciones permitidas antes de enviar</span>
                  <select
                    value={creatorPlayLimit}
                    onChange={(event) => setCreatorPlayLimit(Number(event.target.value))}
                  >
                    {[1, 2, 3].map((value) => (
                      <option key={value} value={value}>
                        {value}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {part && (
                <p className="muted">
                  {part.name}: {categoryLabel(part.task_type)} · {part.item_count} questions ·{" "}
                  {part.instructions}
                </p>
              )}

              <label className="field">
                <span>Título (opcional)</span>
                <input
                  type="text"
                  value={creatorTitle}
                  onChange={(event) => setCreatorTitle(event.target.value)}
                  placeholder="e.g. Podcast: the future of remote work"
                />
              </label>

              <label className="field">
                <span>Transcript ({transcriptWords} words, 80 minimum)</span>
                <textarea
                  rows={8}
                  value={creatorTranscript}
                  onChange={(event) => setCreatorTranscript(event.target.value)}
                  placeholder="Pega lo que se dice en la grabación, con la mayor exactitud posible."
                />
              </label>

              <label className="field">
                <span>Archivo de audio (opcional)</span>
                <input
                  type="file"
                  accept="audio/*,.mp3,.m4a,.ogg,.wav,.webm"
                  onChange={(event) => setCreatorFile(event.target.files?.[0] ?? null)}
                />
              </label>

              <div className="exercise-actions">
                <span className="muted">
                  The generated questions are validated before you see them and are not an
                  official Cambridge task.
                </span>
                <button
                  type="button"
                  className="button"
                  onClick={() => void createTask()}
                  disabled={creating || !selectedPart || transcriptWords < 80}
                >
                  {creating ? "Escribiendo las preguntas…" : "Crear tarea"}
                </button>
              </div>
            </div>
          )}

          {tasks.length === 0 ? (
            <EmptyState title="No hay tareas de listening para este nivel" />
          ) : (
            <div className="topic-grid">
              {tasks.map((entry) => (
                <article key={entry.id} className="topic-card topic-card--static">
                  <div className="topic-card__top">
                    <Badge tone="info">Parte {entry.part}</Badge>
                    <span className="muted">{exerciseLabel(entry.exercise_type)}</span>
                    {entry.custom && <Badge tone="neutral">Tuya</Badge>}
                  </div>
                  <h3>{entry.title}</h3>
                  <p>{entry.instructions}</p>
                  <div className="topic-card__footer">
                    <span className="muted">
                      {entry.item_count} preguntas · hasta {entry.play_limit} reproducciones
                    </span>
                    {entry.attempted && <Badge tone="success">Hecha</Badge>}
                    <button
                      type="button"
                      className="button button--small"
                      onClick={() => void openTask(entry.id)}
                      disabled={busy}
                    >
                      Abrir
                    </button>
                    {entry.custom && (
                      <button
                        type="button"
                        className="button button--small button--secondary"
                        onClick={() => void removeTask(entry.id)}
                        disabled={busy}
                      >
                        Borrar
                      </button>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {task && (
        <>
          <section className="panel">
            <div className="exercise-intro__meta">
              <Badge tone="info">Part {task.part}</Badge>
              <Badge tone={task.audio_mode === "SYNTHESISED" ? "warning" : "success"}>
                {task.audio_mode === "SYNTHESISED" ? "Audio sintetizado" : "Audio grabado"}
              </Badge>
              <span className="muted">
                {task.items.length} questions · {formatTime(elapsed)}
              </span>
            </div>
            <h2>{task.title}</h2>
            <p className="instructions">{task.instructions}</p>

            <div className="listening-controls">
              <button
                type="button"
                className="button"
                onClick={() => void playAudio()}
                disabled={isPlaying || playBusy || !canPlay || Boolean(result)}
              >
                {isPlaying ? "Reproduciendo…" : playsUsed === 0 ? "Reproducir" : "Reproducir otra vez"}
              </button>
              {isPlaying && (
                <button type="button" className="button button--secondary" onClick={stopAudio}>
                  Stop
                </button>
              )}
              <span className="muted">
                {unlimited
                  ? "Reproducciones ilimitadas tras enviar"
                  : examMode
                    ? `${playsLeft ?? 0} of ${task.play_limit} plays left`
                    : "Modo práctica · las repeticiones no cuentan"}
              </span>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={!examMode}
                  onChange={(event) => setExamMode(!event.target.checked)}
                  disabled={Boolean(result) || unlimited}
                />
                <span>Permitir reproducciones ilimitadas</span>
              </label>
            </div>
            {task.audio_available && (
              <audio
                ref={audioRef}
                src={audioSrc ?? undefined}
                preload="none"
                onEnded={() => {
                  setPlaying(false);
                  setAudioSrc(null);
                }}
                onPause={() => setPlaying(false)}
                onPlay={() => setPlaying(true)}
                onError={() => {
                  setPlaying(false);
                  setError("No se pudo cargar el audio. Pulsa play para volver a pedirlo.");
                }}
              />
            )}
            <p className="muted">
              {task.audio_available
                ? "Audio grabado servido por el servidor. El límite de reproducciones se cuenta en el servidor, así que recargar la página no da reproducciones extra."
                : "La voz la genera tu navegador, así que la pronunciación y el acento no son los del examen real."}{" "}
              In exam mode the transcript stays hidden until you submit.
            </p>
          </section>

          {result && (
            <section
              className={`score-banner ${
                result.percentage === 100
                  ? "score-banner--perfect"
                  : result.percentage >= 60
                    ? "score-banner--good"
                    : "score-banner--low"
              }`}
            >
              <div>
                <span className="score-banner__label">Tu puntuación</span>
                <strong>
                  {result.score} / {result.max_score} · {result.percentage}%
                </strong>
              </div>
              <span>
                {result.correct_count} of {result.item_count} correct
              </span>
            </section>
          )}

          <form
            className="exercise-form"
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            {task.items.map((item) => {
              const outcome = result?.results.find((entry) => entry.item_id === item.id);
              const className = outcome
                ? outcome.is_correct
                  ? "item-card item-card--correct"
                  : "item-card item-card--incorrect"
                : "item-card";
              return (
                <article key={item.id} className={className}>
                  <div className="item-card__head">
                    <span className="item-number">{item.position}</span>
                    <p className="item-prompt">{item.prompt}</p>
                  </div>

                  {item.options.length > 0 ? (
                    <fieldset className="options" disabled={Boolean(result)}>
                      <legend className="sr-only">Elige una opción</legend>
                      {item.options.map((option, index) => {
                        const inputId = `${item.id}-${index}`;
                        return (
                          <label key={inputId} htmlFor={inputId} className="option">
                            <input
                              id={inputId}
                              type="radio"
                              name={`item-${item.id}`}
                              value={option}
                              checked={(answers[item.id] ?? "") === option}
                              onChange={() =>
                                setAnswers((previous) => ({ ...previous, [item.id]: option }))
                              }
                            />
                            <span className="option__letter">{LETTERS[index]}</span>
                            <span>{option}</span>
                          </label>
                        );
                      })}
                    </fieldset>
                  ) : (
                    <label className="field">
                      <span>Tu respuesta</span>
                      <input
                        type="text"
                        value={answers[item.id] ?? ""}
                        disabled={Boolean(result)}
                        autoComplete="off"
                        spellCheck={false}
                        placeholder="Escribe las palabras que faltan"
                        onChange={(event) =>
                          setAnswers((previous) => ({ ...previous, [item.id]: event.target.value }))
                        }
                      />
                    </label>
                  )}

                  {outcome && (
                    <div
                      className={`feedback feedback--${outcome.is_correct ? "correct" : "incorrect"}`}
                    >
                      <strong>{outcome.is_correct ? "Correcto" : "Incorrecto"}</strong>
                      {!outcome.is_correct && outcome.correct_answers.length > 0 && (
                        <p>
                          Correct answer: <strong>{outcome.correct_answers[0]}</strong>
                        </p>
                      )}
                      <p>{outcome.explanation || outcome.feedback}</p>
                    </div>
                  )}
                </article>
              );
            })}

            <div className="exercise-actions">
              <span className="muted">
                {task.items.filter((item) => (answers[item.id] ?? "").trim()).length} of{" "}
                {task.items.length} answered
              </span>
              {result ? (
                <button type="button" className="button" onClick={closeTask}>
                  Choose another task
                </button>
              ) : (
                <button type="submit" className="button" disabled={!allAnswered || busy}>
                  {busy ? "Corrigiendo…" : "Enviar respuestas"}
                </button>
              )}
            </div>
          </form>

          {transcript && (
            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Transcripción</h2>
                  <p>Se revela al enviar, para que puedas comprobar qué se te escapó.</p>
                </div>
              </div>
              <div className="transcript">{transcript}</div>
              <p className="muted">
                Reading the transcript is useful for review, but it is not the same as listening
                practice. Re-listen before reading if you want to train comprehension.
              </p>
            </section>
          )}

          {result && (
            <section className="panel">
              <h2>Análisis de distractores</h2>
              <p className="muted">
                Wrong answers usually follow a word you heard, not the meaning. Compare each
                incorrect option with the transcript.
              </p>
              <ul className="priority-list">
                {result.results
                  .filter((entry) => !entry.is_correct)
                  .map((entry) => (
                    <li key={entry.item_id}>
                      <strong>{entry.prompt}</strong> — you chose “{entry.user_answer || "(blank)"}”; the
                      correct answer was “{entry.correct_answers[0]}”.
                    </li>
                  ))}
                {result.results.every((entry) => entry.is_correct) && (
                  <li>No hay respuestas incorrectas que analizar.</li>
                )}
              </ul>
            </section>
          )}
        </>
      )}

      <p className="muted">
        ¿Necesitas el tiempo real del examen? Usa{" "}
        <Link to="/mock-exams">Exámenes completos</Link> cuando quieras.
      </p>
    </div>
  );
}
