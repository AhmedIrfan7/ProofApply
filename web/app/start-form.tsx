import { type FormEvent, useEffect, useState } from "react";
import { type Details, type Entry, lastDetails, start } from "./api";
import type { Student } from "./account";
import { JobPost } from "./job-post";
import { Projects } from "./projects";

const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

const EMPTY: Entry = { title: "", place: "", dates: "", details: [] };

type Props = { student: Student | null; onStart: (id: string) => void };

export function StartForm(props: Props) {
  const [last, setLast] = useState<Details | null>();
  useEffect(() => {
    lastDetails().then(setLast, () => setLast(null));
  }, []);
  if (last === undefined) return <p role="status">Loading</p>;
  return <Form last={last} {...props} />;
}

function Form({ last, student, onStart }: Props & { last: Details | null }) {
  const old = last?.profile;
  const [education, setEducation] = useState<Entry[]>(old?.education ?? [EMPTY]);
  const [experience, setExperience] = useState<Entry[]>(old?.experience ?? []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name: string) => String(form.get(name) ?? "").trim();
    const filled = (entries: Entry[]) => entries.filter((entry) => entry.title.trim());
    setBusy(true);
    setError("");
    try {
      const { id } = await start(
        read("post"),
        {
          name: read("name"),
          email: read("email"),
          phone: read("phone") || null,
          location: read("location") || null,
          links: lines(read("links")),
          education: filled(education),
          experience: filled(experience),
          other_skills: lines(read("skills")),
          commit_emails: lines(read("commits")),
          github_login: read("login") || null,
        },
        [...form.getAll("chosen").map(String), ...lines(read("repositories"))],
      );
      onStart(id);
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit}>
      <h1>Start an application</h1>
      {last && <p className="quiet">We filled in your details from last time.</p>}
      <JobPost />
      {student ? (
        <Projects student={student} last={last?.repositories ?? []} />
      ) : (
        <>
          <Field label="Your projects" hint="Public GitHub addresses, one per line, up to 8.">
            <textarea
              name="repositories"
              required
              rows={3}
              placeholder="https://github.com/you/project"
              defaultValue={last?.repositories.join("\n")}
            />
          </Field>

          <h2>Which commits are yours?</h2>
          <p className="quiet">
            We only use code that you worked on. These details never appear in your CV.
          </p>
          <div className="row">
            <Field label="GitHub username">
              <input
                name="login"
                required
                autoComplete="off"
                defaultValue={old?.github_login ?? ""}
              />
            </Field>
            <Field label="Email addresses you commit with" hint="One per line.">
              <textarea name="commits" rows={2} defaultValue={old?.commit_emails.join("\n")} />
            </Field>
          </div>
        </>
      )}

      <h2>About you</h2>
      <p className="quiet">We cannot check this part, so the evidence report says so.</p>
      <div className="row">
        <Field label="Name">
          <input name="name" required autoComplete="name" defaultValue={old?.name ?? student?.name} />
        </Field>
        <Field label="Email">
          <input
            name="email"
            type="email"
            required
            autoComplete="email"
            defaultValue={old?.email ?? student?.emails.find((email) => !/noreply/.test(email))}
          />
        </Field>
        <Field label="Phone (optional)">
          <input name="phone" type="tel" autoComplete="tel" defaultValue={old?.phone ?? ""} />
        </Field>
        <Field label="City (optional)">
          <input
            name="location"
            autoComplete="address-level2"
            defaultValue={old?.location ?? ""}
          />
        </Field>
        <Field label="Links (optional)" hint="One per line, starting with https://">
          <textarea name="links" rows={2} defaultValue={old?.links.join("\n")} />
        </Field>
        <Field label="Other skills (optional)" hint="One per line, such as languages.">
          <textarea name="skills" rows={2} defaultValue={old?.other_skills.join("\n")} />
        </Field>
      </div>
      <Entries title="Education" entries={education} change={setEducation} />
      <Entries title="Experience" entries={experience} change={setExperience} />

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" disabled={busy}>
        {busy ? "Starting" : "Read the job post"}
      </button>
    </form>
  );
}

function Field(props: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      {props.hint && <small>{props.hint}</small>}
      {props.children}
    </label>
  );
}

function Entries(props: {
  title: string;
  entries: Entry[];
  change: (entries: Entry[]) => void;
}) {
  const { title, entries, change } = props;
  const edit = (number: number, part: Partial<Entry>) =>
    change(entries.map((entry, n) => (n === number ? { ...entry, ...part } : entry)));
  return (
    <fieldset>
      <legend>{title}</legend>
      {entries.map((entry, number) => (
        <div className="row entry" key={number}>
          <Field label={title === "Education" ? "Degree" : "Role"}>
            <input
              value={entry.title}
              onChange={(event) => edit(number, { title: event.target.value })}
            />
          </Field>
          <Field label={title === "Education" ? "University" : "Company"}>
            <input
              value={entry.place}
              required={entry.title.trim() !== ""}
              onChange={(event) => edit(number, { place: event.target.value })}
            />
          </Field>
          <Field label="Dates">
            <input
              value={entry.dates}
              required={entry.title.trim() !== ""}
              onChange={(event) => edit(number, { dates: event.target.value })}
            />
          </Field>
          <Field label="Details (optional)" hint="One per line.">
            <textarea
              rows={2}
              defaultValue={entry.details.join("\n")}
              onChange={(event) => edit(number, { details: lines(event.target.value) })}
            />
          </Field>
        </div>
      ))}
      <button type="button" className="secondary" onClick={() => change([...entries, EMPTY])}>
        Add {title.toLowerCase()}
      </button>
    </fieldset>
  );
}
