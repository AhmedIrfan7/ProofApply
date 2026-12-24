# ProofApply: Decisions

Each record says what we chose, what it costs us, and what we rejected. D1 to D12 were agreed on 22 December 2026.

## D1. Core product: verification engine first

Application writing sits on top of it. We build and test the verifier before the full application flow, and it is the last thing we would cut.

**Accepted cost:** we can show classmates a working demo from mid-February, but they cannot use it themselves until the beta opens on 10 March.

*Rejected: a full application assistant with verification as one feature. It would compete with established tools on breadth.*

## D2. Promise: a published error rate plus hard rules in code

> Every technical claim links to your code or is labelled self-reported. We publish how often we get that wrong.

We publish the rate even if it is bad, then work to improve it. Until ClaimBench has a result, we say "being measured" and show no number.

*Rejected: "never invents anything". It cannot be guaranteed with LLMs.*

## D3. First user: final-year FAST CS students with 2+ usable repos

We start with Islamabad campus students applying for software or AI roles in spring 2027. "Usable" means public, containing the student's own commits, and not a tutorial copy.

**Accepted risk:** we decided to build without interviewing students first. We believe they have public repos and will use this, but nobody has counted. The beta is the first real check: if fewer than 6 of the 10 testers have 2+ usable repos, or fewer than 7 finish an application without help, we stop and rethink before the pilot.

*Rejected: any job seeker. Too broad to learn from.*

## D4. Budget and time

Spend as little as possible: about $18 expected through the April pilot, with a hard cap of $50. Small models everywhere, and a paid upgrade only when a benchmark result justifies it. See the cost estimate in [plan.md](plan.md).

The roadmap assumes 10 hours a week, not counting exam weeks.

## D5. Orchestration: LangGraph

Named in 18% of global postings, and already familiar. The verification code never imports it, so we can replace it later.

*Rejected: Pydantic AI with DBOS. Cleaner and more durable, but named in about 1%.*

## D6. Agents: two real agents plus three fixed LLM steps

The company researcher and evidence investigator are agents. Intake, writer and claim verifier are fixed steps. We compare all of it with a single-call baseline and publish the result. If the baseline does as well, we simplify.

*Rejected: a fully autonomous team of five or more. More cost and more ways to fail.*

## D7. Hosting: Azure Container Apps, pay-as-you-go

The student credit is not available to us. Azure's free monthly amount covers about 100 hours awake for one small container (0.5 vCPU, 1 GiB), so we expect to pay $0.

| Hours awake | Azure per month |
|---|---:|
| Up to about 3 a day (expected) | $0 |
| 6 a day | about $4 |
| 24 a day (worst case) | about $34 |

**Accepted risk:** pay-as-you-go has no hard spending limit, and budget alerts only send an email.

**Rules:** one container for website and API, sleeps when idle, never more than one copy running, images stored on GitHub, alerts at $1 and $5. One copy is what holds compute to about $34 a month.

**Timing:** open the account when we first deploy, around February, because the $200 new-customer credit lasts 30 days.

*Rejected: Render's free plan (cannot bill us, but 512 MB and not meant for production) and Google Cloud Run. The app ships as a standard container, so we can still move.*

## D8. LLM providers: two, cheapest models first

Anthropic (Haiku 5.5) and OpenAI (gpt-6-luna), both $0.10 / $0.50, with writer and verifier from different providers. ClaimBench decides any change.

*Rejected: one provider, and free tiers only. Gemini's free tier uses submitted data to improve its products.*

## D9. Private repositories: after the beta, and only if security tests pass

The March beta uses public repos only. Private repos come next, for the April pilot. If any test below fails, they wait for v1.1. We do not ship with a known gap.

| Rule | How |
|---|---|
| We see only what the student picks | A GitHub App with read-only access to code, installed on selected repos. Never GitHub's older `repo` permission, which also allows writing to every private repo |
| Access is short | GitHub's access tokens expire after 1 hour. We request one per run, for the chosen repos only, and never save it |
| Code is not kept | Read into temporary storage and deleted after the run. We keep only the file path, line numbers, commit and a fingerprint of the code |
| Secrets are removed first | Scanned and redacted before any LLM call or log |
| Code never reaches our tracing tool | Traces for private repos contain no code or prompts |
| Private code stays private in the output | The report says "checked in a private repo", with no code, file names or link. The student sees the details |
| Not other people's code | The student confirms they may share it. Employer code is not allowed, and teammates should agree for group projects |
| Never used for ClaimBench | Public repos with consent only |
| Easy to leave | One button removes access and deletes the data |

**Tests before switching it on:** another student cannot reach the data; a planted secret never appears in an LLM call, log or trace; no code remains after a run or a crash; hidden instructions in a repo leak nothing; removing access works immediately.

**What we cannot remove:** snippets go to the LLM provider. Anthropic and OpenAI do not train on API data by default, but may keep it for up to 30 days, or longer in some cases. The student must agree to this first. Anyone who does not can use local mode, where the code never leaves their computer.

**Effect on D2:** a recruiter cannot open a private link, so these claims get their own label: "Verified (private)".

## D10. Email: the app never sends

Students copy the text or open it in their own mail app. Sending through Gmail after approval is a v1.1 option.

*Rejected for the MVP: sending through Gmail. Google's review could delay launch.*

## D11. Licence: Apache-2.0 for everything

*Rejected: AGPL, and a closed product with an open benchmark. Being easy to read, reuse and check matters more to us than stopping copies.*

## D12. Free allowance, own API keys and local models

1. **Free allowance:** the first 40 students get 3 applications each on our key.
2. **Own cloud key:** anyone else, or anyone who has used their 3. The key is sent with each run, never saved and never logged.
3. **Local mode:** the user runs the whole app on their own computer with Ollama. Our server cannot reach a model on someone's laptop.

**Limits, all enforced on our server:**

| Rule | How |
|---|---|
| Only 40 free places | 40 single-use invite codes, handed out personally |
| One place per student | The code is tied to the GitHub account's permanent ID, not the username |
| No more than 3 each | One is deducted in the database *before* any LLM call, so many clicks at once cannot get extra |
| Deleting the account does not reset it | We keep only a scrambled form of the GitHub ID, and say so in the privacy note |
| No endless rewriting | Each application includes 2 rewrites, plus limits on job post length, repo size and total cost |
| Failures on our side | The application is given back automatically |
| Our key never leaks | It stays on the server. If a user's own key fails, we show an error and never fall back to ours |
| Own-key users cannot cost us money | They share our free web search limit. When it runs out, search stops and they paste company details themselves |
| Hard stop | Free usage turns off at $10 in total. Own keys and local mode keep working |

**Known gap:** a student could use a friend's code. That moves a place and never adds one, so the total stays at 120 applications.

**Effect on D2:** the error rate depends on the model, so we publish it per tested model. With an untested model, a claim that only the LLM judged is shown as "check this yourself", never "Verified".

**Order:** any OpenAI-compatible model from Phase 1, own keys and limits in Phase 3, official local mode in v1.1.

*Rejected: our key only (too expensive to grow) and own key required (most students would leave).*

## D13. Sign-in: a GitHub OAuth App that can only read email addresses

*Added on 25 December 2026.*

Students sign in with GitHub. We ask for one permission, `user:email`, because verified addresses show which commits are theirs. We read the profile, the addresses and the list of public projects once, and give the access back right after that. Public projects are then read without any access.

**Accepted cost:** a student who creates a new project or adds an address has to sign in again.

*Rejected for sign-in: a GitHub App. GitHub's documentation does not say that its tokens can read email addresses with this flow, and we do not need its other permissions yet. Private repositories (D9) still need one later.*

## Assumptions to check during the beta

| Assumption | How we check it | If it's wrong |
|---|---|---|
| Students have 2+ usable public repos | Counted at sign-up | Bring private repos forward |
| Students care about unsupported claims | Whether they read and act on flagged claims | Lead with quality and time saved |
| Recruiters value linked evidence | Blind recruiter test in the pilot | Keep evidence for the student's own preparation |
| Students will let us label their claims | Ask at sign-up, off by default | Use only our own and open-source repos |
