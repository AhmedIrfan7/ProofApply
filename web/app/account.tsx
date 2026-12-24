import { type FormEvent, useState } from "react";
import { deleteEverything, type Me, type OwnKey, sendInvite, setOwnKey, signOut } from "./api";

export type Student = Extract<Me, { hosted: true }>;

export function Welcome({ failed }: { failed: boolean }) {
  return (
    <section>
      <h1>A job application where every claim points to your code</h1>
      {failed && (
        <p className="error" role="alert">
          The sign-in did not work. Please try again.
        </p>
      )}
      <ol className="how">
        <li>Paste a job post or a screenshot of it, and choose your public projects.</li>
        <li>We search your code for what the job asks, and check every claim against it.</li>
        <li>You see the lines of code behind each claim, and approve or reject it.</li>
        <li>You get a CV, an email, a LinkedIn message and a report with the evidence.</li>
      </ol>
      <p>
        <a className="button" href="/api/sign-in">
          Sign in with GitHub
        </a>
      </p>
      <p className="quiet">
        We learn your name, your email addresses and the list of your public projects, and we do
        not keep the access. We never send anything for you, and you can delete everything at any
        time. <a href="/privacy/">What happens with your data</a>
      </p>
    </section>
  );
}

export function Account({ me, changed }: { me: Student; changed: () => Promise<void> }) {
  const [own, setOwn] = useState<OwnKey | null>(null);
  const [open, setOpen] = useState(me.free === 0);
  const [error, setError] = useState("");

  const act = async (work: () => Promise<unknown>) => {
    try {
      await work();
      setError("");
      await changed();
    } catch (problem) {
      setError((problem as Error).message);
    }
  };
  const use = (key: OwnKey | null) => {
    setOwnKey(key);
    setOwn(key);
    setOpen(false);
  };

  return (
    <section className="account" aria-label="Your account">
      <p>
        Signed in as <strong>{me.login}</strong>.{" "}
        {own ? `Using your own key for ${own.service}.` : freeText(me.free)}
      </p>
      {me.free === null && !own && (
        <form
          className="inline"
          onSubmit={(event) => {
            event.preventDefault();
            const code = String(new FormData(event.currentTarget).get("code"));
            void act(() => sendInvite(code));
          }}
        >
          <label>
            Invite code <input name="code" required autoComplete="off" maxLength={100} />
          </label>
          <button type="submit">Use code</button>
        </form>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary>Your key and account</summary>
        <h2>Your own API key</h2>
        {own ? (
          <button type="button" className="secondary" onClick={() => use(null)}>
            Forget the key
          </button>
        ) : (
          <KeyForm services={me.services} use={use} />
        )}
        <h2>Your account</h2>
        <div className="answers">
          <button
            type="button"
            className="secondary"
            onClick={() => {
              use(null);
              void act(signOut);
            }}
          >
            Sign out
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => {
              if (window.confirm("Delete your account and all applications? This is final.")) {
                use(null);
                void act(deleteEverything);
              }
            }}
          >
            Delete everything about me
          </button>
        </div>
        <p className="quiet">
          After deleting, we only keep how many free applications you used, and how much you used
          today, next to a scrambled form of your GitHub ID.
        </p>
      </details>
    </section>
  );
}

function freeText(free: number | null): string {
  if (free === null) return "Enter an invite code for 3 free applications, or use your own key.";
  if (free === 0) return "You have used your free applications. Go on with your own key.";
  return `${free} free ${free === 1 ? "application" : "applications"} left.`;
}

function KeyForm({ services, use }: { services: string[]; use: (key: OwnKey) => void }) {
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? "").trim();
    use({ service: read("service"), model: read("model"), key: read("key") });
  };
  return (
    <form onSubmit={submit}>
      <p className="quiet">
        You pay the service, not us. The key stays in this page and goes along with each step. We
        never save it. Parts of your code are sent to the service you choose.
      </p>
      <div className="row">
        <label className="field">
          <span>Service</span>
          <select name="service">
            {services.map((service) => (
              <option key={service}>{service}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Model</span>
          <input name="model" required autoComplete="off" placeholder="Name of the model" />
        </label>
      </div>
      <label className="field">
        <span>API key</span>
        <input name="key" type="password" required autoComplete="off" />
      </label>
      <button type="submit">Use this key</button>
    </form>
  );
}
