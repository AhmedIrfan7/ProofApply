import { useState } from "react";
import { type Application, fileUrl } from "./api";
import { NotUsed, SafeLink } from "./claims";
import { Company } from "./company";

export function Ready({ application }: { application: Application }) {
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
      {application.gaps.length > 0 && (
        <>
          <h2>What the job also asks for</h2>
          <p>
            Your application does not show these. If you can do one of them, say so yourself. If
            not, be ready for the question.
          </p>
          <ul>
            {application.gaps.map((need) => (
              <li key={need.id}>
                {need.summary}
                {!need.required && <span className="tag">a plus</span>}
              </li>
            ))}
          </ul>
        </>
      )}
      <Company application={application} />
      <NotUsed application={application} />
      <p>
        <a href="#">Start another application</a>
      </p>
    </section>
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
