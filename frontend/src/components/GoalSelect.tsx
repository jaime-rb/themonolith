import { useProfile } from "../context/ProfileContext";
import { useAsync } from "../hooks/useAsync";
import { api } from "../services/api";

/**
 * Target exam selector. Independent from the practice level: a learner can
 * practise B2 content while preparing C1 Advanced.
 */
export function GoalSelect() {
  const { profile, update } = useProfile();
  const exams = useAsync(() => api.examOptions(), []);

  if (!profile) return null;

  function handleChange(value: string) {
    if (!profile) return;
    void update(profile.id, { target_exam: value || null });
  }

  return (
    <label className="goal-select">
      <span className="level-select__label">Objetivo de examen</span>
      <select
        value={profile.target_exam ?? ""}
        onChange={(event) => handleChange(event.target.value)}
        aria-label="Objetivo de examen"
        disabled={exams.loading}
      >
        <option value="">Sin examen concreto</option>
        {(exams.data ?? []).map((exam) => (
          <option key={exam.id} value={exam.id}>
            {exam.level} · {exam.name}
          </option>
        ))}
      </select>
    </label>
  );
}
