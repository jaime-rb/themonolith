import { useLevel } from "../context/LevelContext";

export function LevelSelect({ compact = false }: { compact?: boolean }) {
  const { level, setLevel, levels, levelsLoading } = useLevel();

  return (
    <label className={`level-select ${compact ? "level-select--compact" : ""}`}>
      <span className="level-select__label">Level of practice</span>
      <select
        value={level}
        onChange={(event) => setLevel(event.target.value)}
        disabled={levelsLoading || levels.length === 0}
        aria-label="Level of practice"
      >
        {levels.length === 0 && <option value={level}>{level}</option>}
        {levels.map((entry) => (
          <option key={entry.code} value={entry.code}>
            {entry.code} · {entry.exam_name}
          </option>
        ))}
      </select>
    </label>
  );
}
