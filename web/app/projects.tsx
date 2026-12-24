import { useState } from "react";
import type { Student } from "./account";

const MOST = 8;
const nameOf = (address: string) => address.replace("https://github.com/", "");

/** Choose from the public projects that GitHub told us about, or type another one. */
export function Projects({ student, last }: { student: Student; last: string[] }) {
  const known = student.repositories;
  const [chosen, setChosen] = useState(() => new Set(known.filter((name) => last.includes(name))));
  const [search, setSearch] = useState("");

  const toggle = (address: string) => {
    const next = new Set(chosen);
    if (!next.delete(address)) next.add(address);
    setChosen(next);
  };
  const fits = (address: string) =>
    nameOf(address).toLowerCase().includes(search.trim().toLowerCase());

  return (
    <fieldset>
      <legend>Your projects</legend>
      <p className="quiet">
        Choose up to {MOST}. Only commits by {[student.login, ...student.emails].join(", ")} count
        as yours. If you commit with another address, add it in your GitHub settings and sign in
        again.
      </p>
      {known.length > 10 && (
        <label className="field">
          <span>Find a project</span>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
      )}
      <ul className="picks">
        {known.map((address) => (
          <li key={address} hidden={!fits(address)}>
            <label>
              <input
                type="checkbox"
                name="chosen"
                value={address}
                checked={chosen.has(address)}
                disabled={!chosen.has(address) && chosen.size >= MOST}
                onChange={() => toggle(address)}
              />{" "}
              {nameOf(address)}
            </label>
          </li>
        ))}
      </ul>
      <label className="field">
        <span>Other public projects you worked on</span>
        <small>GitHub addresses, one per line.</small>
        <textarea
          name="repositories"
          rows={2}
          required={chosen.size === 0}
          defaultValue={last.filter((address) => !known.includes(address)).join("\n")}
        />
      </label>
    </fieldset>
  );
}
