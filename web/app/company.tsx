import type { Application } from "./api";
import { SafeLink } from "./claims";

export function Company({ application }: { application: Application }) {
  const { company, job } = application;
  if (!company || (company.facts.length === 0 && !company.note)) return null;
  const online = company.facts.some((fact) => fact.link);
  return (
    <>
      <h2>About {job?.company || "the company"}</h2>
      {online && (
        <p>
          We read this on the web. Companies can share a name, so open the links and make sure that
          it is the right one.
        </p>
      )}
      <ul className="facts">
        {company.facts.map((fact) => (
          <li key={fact.text}>
            {fact.text}
            <span className="quiet">
              <q>{fact.quote}</q> <SafeLink href={fact.link}>{fact.source}</SafeLink>
              {fact.date && `, ${fact.date}`}
            </span>
          </li>
        ))}
      </ul>
      {company.note && <p className="quiet">{company.note}</p>}
    </>
  );
}
