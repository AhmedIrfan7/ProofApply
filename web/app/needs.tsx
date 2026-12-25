import { useState } from "react";
import { type Application, keepNeeds } from "./api";
import type { Act } from "./page";

export function Needs({ application, act }: { application: Application; act: Act }) {
  const needs = application.job?.needs ?? [];
  const [kept, setKept] = useState(() => new Set(needs.map((need) => need.id)));
  const [busy, setBusy] = useState(false);

  const toggle = (id: string) => {
    const next = new Set(kept);
    if (!next.delete(id)) next.add(id);
    setKept(next);
  };

  if (needs.length === 0) {
    return (
      <section>
        <h1>We found no needs in this job post</h1>
        <p>
          Check that you pasted the whole post, then <a href="#">start again</a>.
        </p>
      </section>
    );
  }
  return (
    <section>
      <h1>Is this what the job asks for?</h1>
      <p>
        {application.job?.title || "Job title not found"}
        {application.job?.company && `, ${application.job.company}`}
      </p>
      <p className="quiet">Untick anything we got wrong. We search your code for the rest.</p>
      <ul className="cards">
        {needs.map((need) => (
          <li key={need.id}>
            <label className="choice">
              <input
                type="checkbox"
                checked={kept.has(need.id)}
                onChange={() => toggle(need.id)}
              />
              <span>
                <strong>{need.summary}</strong>
                {!need.required && <> <span className="tag">a plus</span></>}
                <q>{need.quote}</q>
              </span>
            </label>
          </li>
        ))}
      </ul>
      <button
        type="button"
        disabled={busy || kept.size === 0}
        onClick={async () => {
          setBusy(true);
          await act(() => keepNeeds(application.id, [...kept]));
          setBusy(false);
        }}
      >
        Search my code
      </button>
    </section>
  );
}
