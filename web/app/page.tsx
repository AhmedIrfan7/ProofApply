"use client";

import { useCallback, useEffect, useState } from "react";
import { Account, type Student, Welcome } from "./account";
import { type Application, type Me, me as whoAmI, retry, show } from "./api";
import { Claims } from "./claims";
import { Needs } from "./needs";
import { Ready } from "./ready";
import { Saved } from "./saved";
import { StartForm } from "./start-form";

const STEPS = ["Describe the job", "Confirm the needs", "Review the claims", "Copy and download"];

export default function Page() {
  const [id, setId] = useState<string | null>(null);
  const [application, setApplication] = useState<Application | null>(null);
  const [error, setError] = useState("");
  const [me, setMe] = useState<Me | null>(null);
  const [failed, setFailed] = useState(false);

  const refreshMe = useCallback(async () => {
    try {
      setMe(await whoAmI());
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, []);
  useEffect(() => void refreshMe(), [refreshMe]);

  // The address holds the id, so that reloading the page does not lose the work.
  useEffect(() => {
    const read = () => {
      setApplication(null);
      setError("");
      const place = window.location.hash.slice(1);
      setFailed(place === "sign-in-failed");
      setId(/^[0-9a-f-]{36}$/.test(place) ? place : null);
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  const refresh = useCallback(async () => {
    if (!id) return;
    try {
      setApplication(await show(id));
      setError("");
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, [id]);

  const student: Student | null = me?.hosted ? me : null;
  const inside = me !== null && (!me.hosted || me.login !== null);
  const status = application?.status;
  const waiting = inside && (application === null || status === "working");
  // A free application is taken at the start, and given back if we fail.
  useEffect(() => {
    if (student && status && status !== "working") void refreshMe();
  }, [id, status]);
  useEffect(() => {
    if (!id || !waiting) return;
    void refresh();
    const timer = setInterval(refresh, 1500);
    return () => clearInterval(timer);
  }, [id, waiting, refresh]);

  /** Do something on the server, then show where the application is now. */
  const act = async (work: () => Promise<unknown>) => {
    try {
      await work();
      await refresh();
    } catch (problem) {
      setError((problem as Error).message);
    }
  };

  return (
    <main>
      <header>
        <a href="#" className="brand">
          ProofApply
        </a>
        <p>Job applications you can defend in an interview.</p>
      </header>
      {inside && (
        <ol className="steps" aria-label="Steps">
          {STEPS.map((name, number) => (
            <li key={name} aria-current={number === step(id, application) ? "step" : undefined}>
              {name}
            </li>
          ))}
        </ol>
      )}
      {inside && id && (
        <p>
          <a href="#">All applications</a>
        </p>
      )}
      {inside && student && <Account me={student} changed={refreshMe} />}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {me && !inside && <Welcome failed={failed} />}
      {inside && !id && (
        <>
          <Saved />
          <StartForm student={student} onStart={(name) => (window.location.hash = name)} />
        </>
      )}
      {inside && id && application && (
        <Current application={application} act={act} hosted={student !== null} />
      )}
      {!error && (!me || (inside && id && !application)) && <p role="status">Loading</p>}
    </main>
  );
}

function step(id: string | null, application: Application | null): number {
  if (!id || !application?.job) return 0;
  if (application.status === "ready") return 3;
  return application.draft || application.status === "review claims" ? 2 : 1;
}

export type Act = (work: () => Promise<unknown>) => Promise<void>;

function Current(props: { application: Application; act: Act; hosted: boolean }) {
  const { application, act, hosted } = props;
  switch (application.status) {
    case "working":
      return (
        <section>
          <h1>Working on it</h1>
          <p role="status" className="progress">
            {application.progress || "Starting"}
          </p>
          <p className="quiet">
            {hosted
              ? "This usually takes a few minutes."
              : "This can take several minutes with a model on your own computer."}{" "}
            You can close this page and come back.
          </p>
        </section>
      );
    case "confirm needs":
      return <Needs application={application} act={act} />;
    case "review claims":
      return <Claims application={application} act={act} />;
    case "ready":
      return <Ready application={application} act={act} />;
    case "failed":
      return (
        <section>
          <h1>This step did not finish</h1>
          <p>{application.progress}</p>
          <button type="button" onClick={() => act(() => retry(application.id))}>
            Try again
          </button>
        </section>
      );
  }
}
