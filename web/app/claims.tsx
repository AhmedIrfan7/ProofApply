import { useState } from "react";
import { type Application, type Claim, decide } from "./api";
import type { Act } from "./page";

export function Claims({ application, act }: { application: Application; act: Act }) {
  const waiting = application.claims.filter((claim) => application.undecided.includes(claim.id));
  const [choices, setChoices] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const done = waiting.every((claim) => claim.id in choices);

  return (
    <section>
      <h1>Can you defend each of these?</h1>
      <p>
        An AI model and fixed rules think that your code supports these claims.{" "}
        <strong>They can be wrong.</strong> Say yes only if the claim is true and you could explain
        it in an interview.
      </p>
      <ul className="cards">
        {waiting.map((claim) => (
          <li key={claim.id}>
            <ClaimText claim={claim} />
            <div className="answers" role="group" aria-label={`Your answer to: ${claim.text}`}>
              {[true, false].map((yes) => (
                <button
                  key={String(yes)}
                  type="button"
                  className="secondary"
                  aria-pressed={choices[claim.id] === yes}
                  onClick={() => setChoices({ ...choices, [claim.id]: yes })}
                >
                  {yes ? "Yes, use it" : "No, leave it out"}
                </button>
              ))}
            </div>
          </li>
        ))}
      </ul>
      <button
        type="button"
        disabled={busy || !done}
        onClick={async () => {
          setBusy(true);
          await act(() => decide(application.id, choices));
          setBusy(false);
        }}
      >
        {done ? "Make my application" : "Answer every claim first"}
      </button>
      <NotUsed application={application} />
    </section>
  );
}

function ClaimText({ claim }: { claim: Claim }) {
  return (
    <>
      <p className="claim">{claim.text}</p>
      <p className="quiet">
        {claim.project}
        {claim.role && `. Your part: ${claim.role}`}
      </p>
      <ul className="code">
        {claim.evidence.map((place) => (
          <li key={`${place.path} ${place.cell} ${place.line}`}>
            <SafeLink href={place.link}>
              {place.path}
              {place.cell !== null && `, cell ${place.cell}`}, line {place.line}
            </SafeLink>
            <pre>{place.text}</pre>
          </li>
        ))}
      </ul>
    </>
  );
}

export function SafeLink({ href, children }: { href: string | null; children: React.ReactNode }) {
  if (!href?.startsWith("https://")) return <span>{children}</span>;
  return (
    <a href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}

export function NotUsed({ application }: { application: Application }) {
  const { left_out: projects, turned_down: claims } = application;
  return (
    <>
      {projects.length > 0 && (
        <p>
          We left out {projects.join(", ")}, because no commit there is yours. If that is wrong,
          start again and add the email address you used.
        </p>
      )}
      {claims.length > 0 && (
        <details>
          <summary>
            {claims.length === 1
              ? "1 other suggestion did not pass the check"
              : `${claims.length} other suggestions did not pass the check`}
          </summary>
          <ul>
            {claims.map((claim) => (
              <li key={claim.id}>
                {claim.text} <span className="quiet">({claim.reason})</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
