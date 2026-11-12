import { useLevel } from "../context/LevelContext";

export function LevelSelect({ compact = false }: { compact?: boolean }) {
  const { level, setLevel, levels, levelsLoading, levelSaveError } = useLevel();

  return (
    <label
      className={`level-select ${compact ? "level-select--compact" : ""}`}
      title={
        levelSaveError
          ? `Level applied in this browser but not saved to the profile: ${levelSaveError}`
          : "Applies to this profile and is remembered next time"
      }
    >
      <span className="level-select__label">
        Level of practice
        {levelSaveError && (
          <span className="level-select__warning" aria-hidden="true">
            {" "}
            !
          </span>
        )}
      </span>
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
