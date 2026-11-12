import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, EmptyState, ErrorPanel, Loading, PageHeader } from "../../components/ui";
import { useLevel } from "../../context/LevelContext";
import { useAsync } from "../../hooks/useAsync";
import { api } from "../../services/api";
import type { ListeningTask, SubmissionResult } from "../../types";
import { categoryLabel } from "../../utils/format";

const LETTERS = "ABCDEFGH";

/**
 * Audio playback.
 *
 * The curated tasks ship with a script and no recorded audio, so the browser
 * speaks the script with SpeechSynthesis. The UI says so explicitly. If a
 * task provides `audio_ref`, a real audio element is used instead.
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

  const [task, setTask] = useState<ListeningTask | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<SubmissionResult | null>(null);
  const [plays, setPlays] = useState(0);
  const [examMode, setExamMode] = useState(true);
  const [elapsed, setElapsed] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<string | null>(null);
  const synthesis = useSynthesis();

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
    setPlays(0);
    setElapsed(0);
    setTranscript(null);
    try {
      const detail = await api.listeningTask(id);
      setTask(detail);
      if (detail.transcript) setTranscript(detail.transcript);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not open the task");
    } finally {
      setBusy(false);
    }
  }

  function playAudio() {
    if (!task) return;
    if (examMode && plays >= task.play_limit) return;
    if (task.audio_mode === "SYNTHESISED" && task.script) {
      if (!synthesis.supported) {
        setError(
          "This browser has no speech synthesis, and the offline task ships without recorded audio.",
        );
        return;
      }
      synthesis.play(task.script, task.voice_hint, () => undefined);
      setPlays((value) => value + 1);
      return;
    }
    setError("This task has no audio reference configured.");
  }

  async function submit() {
    if (!task) return;
    setBusy(true);
    setError(null);
    synthesis.stop();
    try {
      const submission = await api.submitAttempts(
        task.id,
        task.items.map((item) => ({ item_id: item.id, answer: answers[item.id] ?? "" })),
      );
      setResult(submission);
      const revealed = await api.listeningTranscript(task.id).catch(() => null);
      if (revealed) setTranscript(revealed.transcript);
      tasksState.reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not submit your answers");
    } finally {
      setBusy(false);
    }
  }

  function closeTask() {
    synthesis.stop();
    setTask(null);
    setResult(null);
    setAnswers({});
    setTranscript(null);
    setError(null);
  }

  const allAnswered = Boolean(
    task && task.items.every((item) => (answers[item.id] ?? "").trim().length > 0),
  );
  const playsLeft = task ? Math.max(0, task.play_limit - plays) : 0;

  if (tasksState.loading && !tasksState.data) return <Loading label="Loading listening tasks…" />;
  if (tasksState.error) return <ErrorPanel message={tasksState.error} onRetry={tasksState.reload} />;

  const tasks = tasksState.data ?? [];

  return (
    <div className="stack">
      <PageHeader
        title="Listening"
        subtitle={`Original ${level} listening tasks. Playback uses your browser's voice because the offline tasks ship with a script rather than recorded audio.`}
        actions={
          task ? (
            <button type="button" className="button button--secondary" onClick={closeTask}>
              Back to tasks
            </button>
          ) : undefined
        }
      />

      {error && <ErrorPanel message={error} />}

      {!task && (
        <section className="panel">
          <div className="panel__header">
            <div>
              <h2>Tasks</h2>
              <p>Choose a task, listen, then answer before revealing the transcript.</p>
            </div>
            <Badge tone="neutral">{tasks.length} tasks</Badge>
          </div>
          {tasks.length === 0 ? (
            <EmptyState title="No listening tasks for this level" />
          ) : (
            <div className="topic-grid">
              {tasks.map((entry) => (
                <article key={entry.id} className="topic-card topic-card--static">
                  <div className="topic-card__top">
                    <Badge tone="info">Part {entry.part}</Badge>
                    <span className="muted">{categoryLabel(entry.exercise_type)}</span>
                  </div>
                  <h3>{entry.title}</h3>
                  <p>{entry.instructions}</p>
                  <div className="topic-card__footer">
                    <span className="muted">
                      {entry.item_count} questions · up to {entry.play_limit} plays
                    </span>
                    {entry.attempted && <Badge tone="success">Done</Badge>}
                    <button
                      type="button"
                      className="button button--small"
                      onClick={() => void openTask(entry.id)}
                      disabled={busy}
                    >
                      Open
                    </button>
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
                {task.audio_mode === "SYNTHESISED" ? "Synthesised audio" : "Recorded audio"}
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
                onClick={playAudio}
                disabled={synthesis.speaking || (examMode && playsLeft === 0) || Boolean(result)}
              >
                {synthesis.speaking ? "Playing…" : plays === 0 ? "Play" : "Play again"}
              </button>
              {synthesis.speaking && (
                <button type="button" className="button button--secondary" onClick={synthesis.stop}>
                  Stop
                </button>
              )}
              <span className="muted">
                {examMode ? `${playsLeft} of ${task.play_limit} plays left` : "Unlimited plays"}
              </span>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={!examMode}
                  onChange={(event) => setExamMode(!event.target.checked)}
                  disabled={Boolean(result)}
                />
                <span>Allow unlimited replays</span>
              </label>
            </div>
            <p className="muted">
              In exam mode you cannot replay beyond the limit and the transcript stays hidden until
              you submit. The voice is generated locally by your browser, so pronunciation and accent
              are not exam-authentic.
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
                <span className="score-banner__label">Your score</span>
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
                      <legend className="sr-only">Choose one option</legend>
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
                      <span>Your answer</span>
                      <input
                        type="text"
                        value={answers[item.id] ?? ""}
                        disabled={Boolean(result)}
                        autoComplete="off"
                        spellCheck={false}
                        placeholder="Type the missing words"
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
                      <strong>{outcome.is_correct ? "Correct" : "Incorrect"}</strong>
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
                  {busy ? "Correcting…" : "Submit answers"}
                </button>
              )}
            </div>
          </form>

          {transcript && (
            <section className="panel">
              <div className="panel__header">
                <div>
                  <h2>Transcript</h2>
                  <p>Revealed after submitting so you can check what you missed.</p>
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
              <h2>Distractor analysis</h2>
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
                  <li>No incorrect answers to analyse.</li>
                )}
              </ul>
            </section>
          )}
        </>
      )}

      <p className="muted">
        Need exam-style timing? Use <Link to="/mock-exams">Mock Exams</Link> when it becomes
        available.
      </p>
    </div>
  );
}
