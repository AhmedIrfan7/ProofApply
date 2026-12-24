"use client";

import { useCallback, useEffect, useState } from "react";
import { type Application, retry, show } from "./api";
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

  // The address holds the id, so that reloading the page does not lose the work.
  useEffect(() => {
    const read = () => {
      setApplication(null);
      setError("");
      setId(window.location.hash.slice(1) || null);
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

  const waiting = application === null || application.status === "working";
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
      <ol className="steps" aria-label="Steps">
        {STEPS.map((name, number) => (
          <li key={name} aria-current={number === step(id, application) ? "step" : undefined}>
            {name}
          </li>
        ))}
      </ol>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!id && (
        <>
          <Saved />
          <StartForm onStart={(name) => (window.location.hash = name)} />
        </>
      )}
      {id && application && <Current application={application} act={act} />}
      {id && !application && !error && <p role="status">Loading</p>}
    </main>
  );
}

function step(id: string | null, application: Application | null): number {
  if (!id || !application?.job) return 0;
  if (application.status === "ready") return 3;
  return application.draft || application.status === "review claims" ? 2 : 1;
}

export type Act = (work: () => Promise<unknown>) => Promise<void>;

function Current({ application, act }: { application: Application; act: Act }) {
  switch (application.status) {
    case "working":
      return (
        <section>
          <h1>Working on it</h1>
          <p role="status" className="progress">
            {application.progress || "Starting"}
          </p>
          <p className="quiet">
            This can take several minutes with a model on your own computer. You can close this
            page and come back.
          </p>
        </section>
      );
    case "confirm needs":
      return <Needs application={application} act={act} />;
    case "review claims":
      return <Claims application={application} act={act} />;
    case "ready":
      return <Ready application={application} />;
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
