export type Status = "working" | "confirm needs" | "review claims" | "ready" | "failed";

export type Need = {
  id: string;
  summary: string;
  quote: string;
  required: boolean;
  technologies: string[];
};

export type Answer = {
  need: Need;
  claims: string[];
  /** Technologies that were found in the code. */
  skills: string[];
  /** Whether it is in the student's own details. */
  stated: boolean;
  /** Whether only a part of it is shown. */
  partly: boolean;
};

export type Passage = { where: string; text: string; link: string | null };

export type Claim = {
  id: string;
  project: string;
  text: string;
  reason: string;
  /** What the student did, to follow "You". Can be empty. */
  part: string;
  passages: Passage[];
  /** What an interviewer may ask about it. */
  questions: string[];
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
  /** Claims that passed the check, but are not in the draft. */
  spare: Claim[];
  /** The sentence that an AI model wrote freely, until the student has answered. */
  waiting_opening: string;
  can_rewrite: boolean;
  /** Null if there is no limit. */
  rewrites_left: number | null;
  turned_down: Claim[];
  left_out: string[];
  /** What shows each need of the job. */
  answers: Answer[];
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

/** Who is signed in. On your own computer there are no accounts. */
export type Me =
  | { hosted: false }
  | {
      hosted: true;
      services: string[];
      login: string | null;
      name: string;
      emails: string[];
      repositories: string[];
      /** Free applications that are left. Null without an invite. */
      free: number | null;
    };

export type OwnKey = { service: string; model: string; key: string };

/** Only here, in the memory of this page. Closing or reloading the page forgets it. */
let ownKey: OwnKey | null = null;
export const setOwnKey = (key: OwnKey | null) => {
  ownKey = key;
};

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
            headers: { "Content-Type": "application/json", ...keyHeaders(address) },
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

/** The key goes along only where an AI model is asked. */
function keyHeaders(address: string): Record<string, string> {
  if (!ownKey || !/(applications|needs|retry|rewrite|screenshots)$/.test(address)) return {};
  return { "X-Service": ownKey.service, "X-Model": ownKey.model, "X-Own-Key": ownKey.key };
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

export const me = () => send<Me>("/api/me");
export const signOut = () => send<null>("/api/sign-out", {});
export const sendInvite = (code: string) => send<null>("/api/invite", { code });
export const deleteEverything = () => send<null>("/api/me", {}, "DELETE");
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
export const decide = (
  id: string,
  claims: Record<string, boolean>,
  keepOpening: boolean | null,
) =>
  call<null>(`/${id}/claims`, { claims, keep_opening: keepOpening });
export const retry = (id: string) => call<null>(`/${id}/retry`, {});
export const rewrite = (id: string, wish: string) => call<null>(`/${id}/rewrite`, { wish });
export const fileUrl = (id: string, name: string) => `${BASE}/${id}/files/${name}`;
