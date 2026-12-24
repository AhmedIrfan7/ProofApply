export type Status = "working" | "confirm needs" | "review claims" | "ready" | "failed";

export type Need = {
  id: string;
  summary: string;
  quote: string;
  required: boolean;
  technologies: string[];
};

export type Place = {
  path: string;
  cell: number | null;
  line: number;
  text: string;
  link: string | null;
};

export type Claim = {
  id: string;
  project: string;
  text: string;
  needs: string[];
  verdict: string;
  reason: string;
  role: string | null;
  evidence: Place[];
};

export type Skill = { technology: string; project: string; path: string; link: string | null };

export type Fact = {
  text: string;
  quote: string;
  source: string;
  link: string | null;
  date: string | null;
};

export type Application = {
  id: string;
  status: Status;
  progress: string;
  job: { title: string; company: string; needs: Need[] } | null;
  claims: Claim[];
  undecided: string[];
  turned_down: Claim[];
  left_out: string[];
  gaps: Need[];
  company: { facts: Fact[]; note: string } | null;
  draft: {
    projects: { project: string; claims: string[] }[];
    skills: Skill[];
    opening: string;
    email: string;
    linkedin: string;
  } | null;
};

export type Entry = { title: string; place: string; dates: string; details: string[] };

export type Profile = {
  name: string;
  email: string;
  phone: string | null;
  location: string | null;
  links: string[];
  education: Entry[];
  experience: Entry[];
  other_skills: string[];
  commit_emails: string[];
  github_login: string | null;
};

/** What the student did with an application. */
export const STAGES = ["draft", "applied", "interview", "offer", "rejected"] as const;
export type Stage = (typeof STAGES)[number];

export type Summary = {
  id: string;
  created: string;
  stage: Stage;
  status: Status;
  title: string;
  company: string;
};

export type Details = { profile: Profile; repositories: string[] };

const BASE = "/api/applications";

async function call<T>(path: string, body?: unknown, method = "POST"): Promise<T> {
  return send(BASE + path, body, method);
}

async function send<T>(address: string, body?: unknown, method = "POST"): Promise<T> {
  let response: Response;
  try {
    response = await fetch(
      address,
      body === undefined
        ? undefined
        : {
            method,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          },
    );
  } catch {
    throw new Error("Could not reach ProofApply. Is it still running?");
  }
  const text = await response.text();
  const data = text ? JSON.parse(text) : null;
  if (!response.ok) throw new Error(explain(data?.detail));
  return data as T;
}

/** The server sends either a sentence or a list of fields that are wrong. */
function explain(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const names = (item.loc ?? []).filter((part: unknown) => typeof part === "string");
        const place = String(names.at(-1) ?? "").replaceAll("_", " ");
        return `${place}: ${String(item.msg).replace("Value error, ", "")}`;
      })
      .join(". ");
  }
  return "Something went wrong";
}

export const lastDetails = () => send<Details | null>("/api/details");
export const readPictures = (pictures: string[]) =>
  send<{ post: string }>("/api/screenshots", { pictures });
export const list = () => call<Summary[]>("");
export const move = (id: string, stage: Stage) => call<null>(`/${id}/stage`, { stage });
export const remove = (id: string) => call<null>(`/${id}`, {}, "DELETE");
export const show = (id: string) => call<Application>(`/${id}`);
export const start = (post: string, profile: Profile, repositories: string[]) =>
  call<{ id: string }>("", { post, profile, repositories });
export const keepNeeds = (id: string, keep: string[]) => call<null>(`/${id}/needs`, { keep });
export const decide = (id: string, claims: Record<string, boolean>, keepOpening: boolean) =>
  call<null>(`/${id}/claims`, { claims, keep_opening: keepOpening });
export const retry = (id: string) => call<null>(`/${id}/retry`, {});
export const fileUrl = (id: string, name: string) => `${BASE}/${id}/files/${name}`;
