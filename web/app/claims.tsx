import { useState } from "react";
import { type Application, type Claim, decide } from "./api";
import { Company } from "./company";
import type { Act } from "./page";

export function Claims({ application, act }: { application: Application; act: Act }) {
  const waiting = application.claims.filter((claim) => application.undecided.includes(claim.id));
  const [choices, setChoices] = useState<Record<string, boolean>>({});
  const [keepOpening, setKeepOpening] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const opening = application.waiting_opening;
  const done =
    waiting.every((claim) => claim.id in choices) && (!opening || keepOpening !== null);

  return (
    <section>
      {waiting.length > 0 ? (
        <>
          <h1>Can you defend each of these?</h1>
          <p>
            An AI model and fixed rules think that your code supports these claims.{" "}
            <strong>They can be wrong.</strong> Say yes only if the claim is true and you could
            explain it in an interview.
          </p>
        </>
      ) : (
        <h1>One sentence to check</h1>
      )}
      <ul className="cards">
        {waiting.map((claim) => (
          <li key={claim.id}>
            <ClaimText claim={claim} />
            <Answers
              about={claim.text}
              value={choices[claim.id] ?? null}
              onAnswer={(yes) => setChoices((before) => ({ ...before, [claim.id]: yes }))}
            />
          </li>
        ))}
      </ul>
      {application.spare.length > 0 && (
        <details>
          <summary>
            {application.spare.length === 1
              ? "1 more claim passed the check"
              : `${application.spare.length} more claims passed the check`}
          </summary>
          <p>We did not choose these for this job. You know your projects better, so add any that matter.</p>
          <ul className="cards">
            {application.spare.map((claim) => (
              <li key={claim.id}>
                <ClaimText claim={claim} />
                <div className="answers">
                  <button
                    type="button"
                    className="secondary"
                    aria-pressed={choices[claim.id] === true}
                    aria-label={`Add: ${claim.text}`}
                    onClick={() => setChoices((before) => toggled(before, claim.id))}
                  >
                    {choices[claim.id] ? "Added" : "It is true, add it"}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}
      {opening && (
        <>
          <h2>The start of your email</h2>
          <p>
            An AI model wrote this sentence about the job and the company. Say yes only if you mean
            it too.
          </p>
          <ul className="cards">
            <li>
              <p className="claim">{opening}</p>
              <Answers about={opening} value={keepOpening} onAnswer={setKeepOpening} />
            </li>
          </ul>
        </>
      )}
      <button
        type="button"
        disabled={busy || !done}
        onClick={async () => {
          setBusy(true);
          await act(() => decide(application.id, choices, keepOpening));
          setBusy(false);
        }}
      >
        {done ? "Make my application" : "Answer everything first"}
      </button>
      <Company application={application} />
      <NotUsed application={application} />
    </section>
  );
}

function toggled(choices: Record<string, boolean>, id: string): Record<string, boolean> {
  const { [id]: before, ...others } = choices;
  return before ? others : { ...others, [id]: true };
}

function Answers({
  about,
  value,
  onAnswer,
}: {
  about: string;
  value: boolean | null;
  onAnswer: (yes: boolean) => void;
}) {
  return (
    <div className="answers" role="group" aria-label={`Your answer to: ${about}`}>
      {[true, false].map((yes) => (
        <button
          key={String(yes)}
          type="button"
          className="secondary"
          aria-pressed={value === yes}
          onClick={() => onAnswer(yes)}
        >
          {yes ? "Yes, use it" : "No, leave it out"}
        </button>
      ))}
    </div>
  );
}

function ClaimText({ claim }: { claim: Claim }) {
  return (
    <>
      <p className="claim">{claim.text}</p>
      <p className="quiet">
        {claim.project}
        {claim.part && `. You ${claim.part}.`}
      </p>
      <ul className="code">
        {claim.passages.map((passage) => (
          <li key={passage.where}>
            <SafeLink href={passage.link}>{passage.where}</SafeLink>
            <pre>{passage.text}</pre>
          </li>
        ))}
      </ul>
      {claim.questions.length > 0 && (
        <p>
          An interviewer could ask: <em>{claim.questions.join(" ")}</em>
        </p>
      )}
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
