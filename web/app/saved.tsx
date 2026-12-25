import { useCallback, useEffect, useState } from "react";
import { list, move, remove, STAGES, type Stage, type Summary } from "./api";

const nameOf = (entry: Summary) => {
  const unread = entry.status === "working" || entry.status === "failed";
  const title = entry.title || (unread ? "Job post not read yet" : "Job without a title");
  return [title, entry.company].filter(Boolean).join(", ");
};

export function Saved() {
  const [entries, setEntries] = useState<Summary[]>([]);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      setEntries(await list());
      setError("");
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, []);
  useEffect(() => void refresh(), [refresh]);

  const act = async (work: Promise<unknown>) => {
    try {
      await work;
      await refresh();
    } catch (problem) {
      setError((problem as Error).message);
    }
  };

  if (error) {
    return (
      <p className="error" role="alert">
        {error}
      </p>
    );
  }
  if (entries.length === 0) return null;
  return (
    <section>
      <h2>Your applications</h2>
      <ul className="cards">
        {entries.map((entry) => (
          <li key={entry.id} className="saved">
            <div>
              <a href={`#${entry.id}`}>{nameOf(entry)}</a>
              <p className="quiet">
                {new Date(entry.created).toLocaleDateString()}
                {entry.status !== "ready" && `. Now: ${entry.status}`}
              </p>
            </div>
            <select
              aria-label={`Stage of ${nameOf(entry)}`}
              value={entry.stage}
              onChange={(event) => act(move(entry.id, event.target.value as Stage))}
            >
              {STAGES.map((stage) => (
                <option key={stage}>{stage}</option>
              ))}
            </select>
            <button
              type="button"
              className="secondary"
              aria-label={`Delete ${nameOf(entry)}`}
              onClick={() => {
                if (window.confirm(`Delete "${nameOf(entry)}"? This cannot be undone.`)) {
                  void act(remove(entry.id));
                }
              }}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
