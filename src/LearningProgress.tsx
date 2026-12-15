import { useEffect, useState } from "react";
import { api, type LearningRating, type LearningLevel } from "./types";

const levels: [LearningLevel, string][] = [
  ["not_learnt", "Not learnt"],
  ["learning", "Learning"],
  ["competent", "Competent"],
  ["mastered", "Mastered"],
];

export function LearningProgress({
  sessionId,
  initial,
  connected,
}: {
  sessionId: string;
  initial: LearningRating;
  connected: boolean;
}) {
  const [progress, setProgress] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = `/sessions/${sessionId}/progress`;
  useEffect(() => {
    let live = true;
    const refresh = () => {
      if (document.visibilityState !== "visible") return;
      api<LearningRating>(path)
        .then((next) => {
          if (live)
            setProgress((previous) =>
              next.revision >= previous.revision ? next : previous,
            );
        })
        .catch(() => {
          /* A chosen rating reports errors; background refresh retries. */
        });
    };
    refresh();
    const timer = window.setInterval(refresh, 15_000);
    window.addEventListener("focus", refresh);
    return () => {
      live = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [path]);

  async function rate(value: LearningLevel) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const next = await api<LearningRating>(path, "PATCH", {
        value,
        expected_revision: progress.revision,
      });
      setProgress((previous) =>
        next.revision >= previous.revision ? next : previous,
      );
    } catch (e) {
      setError((e as Error).message);
      try {
        setProgress(await api<LearningRating>(path));
      } catch {
        /* Keep the last saved rating. */
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="learning-progress">
      <label>
        Learning progress
        <select
          aria-label="Learning progress"
          disabled={busy}
          value={progress.value}
          onChange={(event) => rate(event.target.value as LearningLevel)}
        >
          {levels.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <small aria-live="polite">
        {busy
          ? "Saving…"
          : connected
            ? "Self-rated · shared with roadmap"
            : "Self-rated"}
      </small>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
