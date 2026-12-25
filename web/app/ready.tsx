import { useState } from "react";
import { type Answer, type Application, type Claim, type Need, fileUrl, rewrite } from "./api";
import { NotUsed, SafeLink } from "./claims";
import { Company } from "./company";
import type { Act } from "./page";

export function Ready({ application, act }: { application: Application; act: Act }) {
  const draft = application.draft;
  if (!draft) return null;
  return (
    <section>
      <h1>Your application is ready</h1>
      <p>
        ProofApply never sends anything. Read everything once more, then send it yourself.
        {application.claims.length === 0 &&
          " No claims are left in it, so it only holds your skills and what you told us."}
      </p>
      <p className="downloads">
        <a className="button" href={fileUrl(application.id, "cv.pdf")}>
          Download the CV
        </a>
        <a className="button secondary" href={fileUrl(application.id, "evidence.pdf")}>
          Download the evidence
        </a>
      </p>
      <CopyText title="Email" text={draft.email} />
      <CopyText title="LinkedIn message" text={draft.linkedin} />
      <Questions claims={application.claims} />
      <Rewrite application={application} act={act} />
      {draft.skills.length > 0 && (
        <>
          <h2>Skills found in your code</h2>
          <ul>
            {draft.skills.map((skill) => (
              <li key={skill.technology}>
                {skill.technology}:{" "}
                <SafeLink href={skill.link}>
                  {skill.project}, {skill.path}
                </SafeLink>
              </li>
            ))}
          </ul>
        </>
      )}
      <Needs application={application} />
      <Company application={application} />
      <NotUsed application={application} />
      <p>
        <a href="#">Start another application</a>
      </p>
    </section>
  );
}

function Needs({ application }: { application: Application }) {
  const { answers, claims } = application;
  if (answers.length === 0) return null;
  const missing = answers.filter((answer) => shownBy(answer, claims).length === 0);
  const partly = answers.filter((answer) => answer.partly);
  const shown = answers.filter((answer) => !missing.includes(answer) && !partly.includes(answer));
  return (
    <>
      <h2>What the job asks for</h2>
      <p>
        Your application shows {shown.length} of {answers.length} needs
        {partly.length > 0 && `, and a part of ${partly.length} more`}. An AI model matched them,
        so have a look yourself.
      </p>
      {missing.length > 0 && (
        <>
          <h3>Not shown</h3>
          <p>
            If you can do one of these, say so yourself. If not, be ready for the question.
          </p>
          <ul>
            {missing.map(({ need }) => (
              <NeedRow key={need.id} need={need} />
            ))}
          </ul>
        </>
      )}
      <Shown title={`${partly.length} shown in part`} answers={partly} claims={claims} />
      <Shown title={`${shown.length} shown, and by what`} answers={shown} claims={claims} />
    </>
  );
}

function shownBy({ claims: ids, skills, stated }: Answer, claims: Claim[]): string[] {
  return [
    ...claims.filter((claim) => ids.includes(claim.id)).map((claim) => claim.text),
    ...(skills.length > 0 ? [`Your code uses ${skills.join(", ")}.`] : []),
    ...(stated ? ["You state this yourself."] : []),
  ];
}

function Shown({ title, answers, claims }: { title: string; answers: Answer[]; claims: Claim[] }) {
  if (answers.length === 0) return null;
  return (
    <details>
      <summary>{title}</summary>
      <ul className="facts">
        {answers.map((answer) => (
          <NeedRow key={answer.need.id} need={answer.need}>
            {shownBy(answer, claims).map((text) => (
              <span key={text} className="quiet">
                {text}
              </span>
            ))}
          </NeedRow>
        ))}
      </ul>
    </details>
  );
}

function NeedRow({ need, children }: { need: Need; children?: React.ReactNode }) {
  return (
    <li>
      {need.summary}
      {!need.required && <> <span className="tag">a plus</span></>}
      {children}
    </li>
  );
}

function Questions({ claims }: { claims: Claim[] }) {
  if (claims.length === 0) return null;
  return (
    <>
      <h2>Prepare for the interview</h2>
      <p>
        Open the code of each claim and explain it out loud. An interviewer could then ask
        questions like these. Only you see them.
      </p>
      <ul className="facts">
        {claims.map((claim) => (
          <li key={claim.id}>
            <SafeLink href={claim.passages[0]?.link ?? null}>{claim.text}</SafeLink>
            <br />
            {claim.questions.join(" ")}
          </li>
        ))}
      </ul>
    </>
  );
}

function Rewrite({ application, act }: { application: Application; act: Act }) {
  const [wish, setWish] = useState("");
  const [busy, setBusy] = useState(false);
  const { can_rewrite: possible, progress: problem, rewrites_left: left } = application;
  return (
    <>
      <h2>Not happy with it?</h2>
      {problem && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      {possible ? (
        <form
          className="rewrite"
          onSubmit={async (event) => {
            event.preventDefault();
            setBusy(true);
            await act(() => rewrite(application.id, wish));
            setBusy(false);
          }}
        >
          <p>
            Another version chooses again from the claims that passed the check, and starts the
            email differently. It replaces this version. Claims that you turned down stay out.
          </p>
          <label>
            What should be different? <span className="quiet">You can leave this empty</span>
            <input
              value={wish}
              maxLength={300}
              placeholder="More about APIs, less about training models"
              onChange={(event) => setWish(event.target.value)}
            />
          </label>
          <button type="submit" className="secondary" disabled={busy}>
            Write another version
          </button>
          {left !== null && <span className="quiet"> {left} of 2 left</span>}
        </form>
      ) : (
        <p>
          {left === 0
            ? "You have used both rewrites of this application."
            : "No claims are left to write another version with."}
        </p>
      )}
    </>
  );
}

function CopyText({ title, text }: { title: string; text: string }) {
  const [said, setSaid] = useState("");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setSaid("Copied");
    } catch {
      setSaid("Could not copy. Select the text instead");
    }
  };
  return (
    <>
      <h2>{title}</h2>
      <pre className="letter">{text}</pre>
      <p>
        <button type="button" className="secondary" onClick={copy}>
          Copy
        </button>{" "}
        <span role="status">{said}</span>
      </p>
    </>
  );
}
