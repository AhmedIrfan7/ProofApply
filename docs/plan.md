# ProofApply: Plan

Status: **final, agreed on 22 December 2026.** Changes from here are recorded in [decisions.md](decisions.md). Evidence for the choices is in [research.md](research.md).

### What we built differently

The rest of this page is the plan as we agreed on it. Where the app differs today:

| Plan | Now |
|---|---|
| Verdicts "Documented" and "Verified (private)" | Not built. A claim that only a README supports is turned down, and only public repos work |
| Claims start as "Verified" | They say "seems to be supported" until ClaimBench has measured the model that checks them. You confirm each one |
| "Be ready to explain this" questions in v1.1 | Built: up to two questions for each claim |
| Local mode with Ollama in v1.1 | Built. It is how you use the app today |
| Claims are extracted again from the finished text | Not needed. Checked claims go into the CV word for word, and the few sentences that the AI writes itself may not state anything about you |
| If a single AI call does as well as our agent, we simplify | [Measured](../claimbench/README.md#one-ai-call-or-our-agent) on a small set, and changed: the agent now starts with one call that reads the README, and searches the code only if too few claims pass |
| Tracing with Langfuse | Not built. The server only logs errors |

## 1. The idea

**The promise:** "Every technical claim links to your code or is labelled self-reported. We publish how often we get that wrong."

**First users:** final-year FAST CS students at the Islamabad campus with 2+ usable public repos, applying for software or AI roles in spring 2027.

Writing is a commodity. Trustworthy checking is not.

### Strengths

- It addresses a problem employers report: they can no longer trust what applicants claim.
- Verification can be measured, so we can show results instead of a demo.
- We have direct access to the first users.

### Weaknesses

| Weakness | Response |
|---|---|
| The basic idea already exists in open source | Compete on code-level checks, authorship and a public benchmark |
| "Never invents anything" cannot be guaranteed with LLMs | Promise a measured error rate, plus hard rules enforced in code |
| Code in a repo doesn't prove the person understands it | Say so openly; ask "be ready to explain this" questions |
| Many true things aren't on GitHub: internships, grades, teamwork | Let users state them, clearly labelled as self-reported |
| Some students have thin or empty GitHub profiles | Checked at beta sign-up; private repos follow in April |
| Recruiters may never open an evidence report | Test with recruiters during the pilot, before building a shareable evidence page |
| Job hunting is seasonal, so users leave | Judge success per job season, not by daily use |

### Differentiators, in order of value

1. Claims checked against **code at a pinned commit**, not READMEs or commit messages.
2. **Authorship checks**, so group projects say "contributed to" when that is the truth.
3. **ClaimBench**, a public test set with published error rates.
4. **Honest gaps:** the tool tells you what the job needs that you cannot prove.

## 2. How claim verification works

This is the product. Everything else supports it.

### Evidence rules

| Claim type | Example | Required evidence |
|---|---|---|
| Technology used | "Built with LangGraph" | Imported **and** used in code; a dependency listing is not enough |
| Feature built | "Tenant isolation with row-level security" | The code that implements it |
| Authorship | "I built" | The candidate's share of commits on those files; otherwise "contributed to" |
| Number | "170 test files" | Calculated by our code, or found in a committed result |
| Outcome | "Cut response time 40%" | A committed benchmark, or self-reported |
| Employment, education | "Interned at X" | Self-reported only |
| Skill level | "Expert in Python" | Not allowed; rewritten as something checkable |

### Verdicts

| Verdict | Meaning | Allowed in the CV? |
|---|---|---|
| **Verified** | Code supports it | Yes, with a link to file, line and commit |
| **Verified (private)** | Code in a private repo supports it | Yes, labelled as private, with no code or link shown |
| **Documented** | Only a README or docs say so | Only with softer wording and user confirmation |
| **Self-reported** | The user states it | Yes, and the evidence report labels it as such |
| **Unsupported** | No evidence, or contradicted | Blocked |

### Three design rules

1. **Evidence first, prose second.** The writer selects from checked evidence. It does not write freely and get checked afterwards.
2. **Check the final text too.** Claims are extracted again from the finished CV, email and message, because rewording can turn "contributed to" into "led".
3. **Code has the last word.** An LLM can flag a claim or propose a verdict, but only deterministic code can approve an export. IDs, quotes, numbers and links are checked without an LLM.

## 3. Architecture

```mermaid
flowchart TD
    U[User: job post text or screenshot] --> I[Intake<br/>LLM step, no tools]
    I --> H1{{User confirms<br/>requirements}}
    H1 --> C[Company researcher<br/>AGENT: web only]
    H1 --> E[Evidence investigator<br/>AGENT: code search only]
    G[(Repo snapshots<br/>pinned commits)] --> E
    C --> L[(Evidence ledger)]
    E --> L
    L --> W[Writer<br/>LLM step, no tools]
    W --> V[Claim verifier<br/>code rules + second LLM]
    V -->|repair once| W
    V --> H2{{User reviews claims<br/>and approves}}
    H2 --> X[Export: CV PDF, email,<br/>LinkedIn text, evidence report]
    X --> T[(Application tracker)]
```

### Who does what

| Component | Type | Tools | Cannot access |
|---|---|---|---|
| Intake | One LLM call | None | Web, repos |
| Company researcher | Agent loop | Web search and fetch, max 4 searches | User data, repos |
| Evidence investigator | Agent loop | READMEs for ideas, read-only code search | Web |
| Writer | One LLM call | None | Web, raw repos |
| Claim verifier | Code rules, then one LLM call per batch | None | The writer's reasoning |
| Orchestrator | LangGraph code, not an LLM | – | – |

**Is this really multi-agent?** Two components are true agents, because they decide their next step from what they find. The others are fixed steps, because their work is predictable. That is deliberate: extra agents add cost and failure points. We will also build a **single-call baseline** and publish the comparison. If it wins, we simplify.

### Recommended stack

| Layer | Choice | Reason |
|---|---|---|
| Backend | Python, FastAPI, Pydantic | Typed, well supported, and strong for LLM work |
| Orchestration | LangGraph with Postgres checkpoints | Most requested framework; supports approval pauses |
| LLM access | Our own small interface, two providers | Avoids LiteLLM; models can be swapped by config |
| Database | One Postgres (Neon) | Data, job queue, checkpoints and text search together |
| Retrieval | Symbol and import index plus Postgres text search | Code questions are mostly exact; add embeddings only if tests show missed evidence |
| Frontend | Next.js, built to static files and served by the API | Familiar, and fits in one container |
| Tracing | Langfuse over OpenTelemetry | Free tier covers a pilot; can be self-hosted |
| Hosting | Azure Container Apps, pay-as-you-go, set up with Terraform | Expected $0 a month; most requested cloud in our samples |
| CI | GitHub Actions: tests, lint, scans, eval gate | A change that worsens verification cannot merge |

Left out on purpose: Kubernetes, Redis, Celery, a separate vector database, fine-tuning. Nothing in the MVP needs them.

**MCP:** we should *publish* a server rather than consume one. Collecting evidence through GitHub's API directly is cheaper and easier to test. [Our server](../mcp-server/README.md) is built earlier than planned. Its `check_claim` tool asks the person's own AI tool the questions, and our fixed rules check the answers.

### Security

| Threat | Defence |
|---|---|
| Hidden instructions in a job post, website or repo | No component combines web access with private data; nothing can send messages |
| A user inflates their own README to pass checks | READMEs never count as proof |
| Leaked keys inside student repos | Scan and redact before any LLM call or log |
| Malicious repo code | Never executed, only read, with size limits |
| One student seeing another's data | Row-level security, with tests that attempt it |
| Approving without reading | Claims are reviewed individually; self-reported ones need explicit confirmation |
| Poisoned dependencies | Locked versions with hashes, and automated audits |
| Runaway cost | Hard limits per application, per user and in total |
| Someone takes more than 3 free applications | Single-use invites tied to a GitHub ID; deducted before any LLM call (see D12) |
| A user's own API key leaks | Used for that run only; never saved, logged or traced |
| Private code leaks (from the April pilot) | Read-only access to chosen repos, 1-hour tokens, nothing kept after the run, no code in traces (see D9) |

Privacy: public repositories only in the MVP, no training on user data, personal details stripped from traces, and a working "delete everything" button.

## 4. MVP

### In

- Sign in with GitHub and choose up to 8 public repositories
- Job post as text or screenshot
- Short company brief with sources
- Tailored CV as a PDF, in one ATS-friendly template
- Application email and LinkedIn message, copied by the user
- Evidence report with links to exact code
- Claim-by-claim review and approval
- Tracker with manual statuses: draft, applied, interview, offer, rejected
- 3 free applications for the first 40 students, then own API key
- Two LLM providers, tracing and cost limits

### Later

| Version | Features |
|---|---|
| **April pilot** | Private repos through a read-only GitHub App, only if every security test in D9 passes; otherwise v1.1 |
| **v1.1** | Official local mode with Ollama; Gmail sending after approval; "be ready to explain this" questions |
| **v1.2** | Shareable evidence page for recruiters; reminders; more CV templates; GitLab and Kaggle |
| **v2** | Job matching; browser extension for autofill; dashboard for career offices |
| **Never** | Automatic mass applying; LinkedIn automation |

## 5. Success criteria

### Verification (the most important)

**ClaimBench:** at least 500 labelled claims from the maintainer's repos, permissively licensed open-source projects, and students who agree to it. We tune on 200 (half unsupported) and never tune on the other 300 (200 unsupported, 100 true). Many unsupported claims can be made by altering true ones, which saves labelling time. If few student repos are included, we say so next to the results, because the error rate may differ for student code. Two people label a shared portion to check that the labels are consistent.

| Metric | MVP target |
|---|---|
| Unsupported claims that slip through | ≤ 2% on at least 200 unsupported held-out claims |
| True claims wrongly blocked | ≤ 15% |
| Evidence links that really support the claim | ≥ 95% |
| Agreement between labellers (Cohen's kappa) | ≥ 0.7 |
| Prompt-injection tests that change a verdict or leak data | 0 |

Sample size matters. Missing 4 of 200 is 2%, but the true rate could then be as high as about 4.5%. We publish the range, not just the headline.

### Quality, cost and adoption

| Area | Metric | Target |
|---|---|---|
| Quality | Recruiters or alumni prefer ours to the student's own version, blind (5+ judges) | ≥ 60% |
| Quality | CVs exported with only minor edits | ≥ 60% |
| Cost | Median per application | ≤ $0.15 |
| Cost | 95th percentile per application | ≤ $0.30 |
| Speed | Job post to first draft | ≤ 3 minutes |
| Adoption | FAST students who complete an application | ≥ 30 of 40 invited |
| Adoption | Of those, students who make a second within 14 days | ≥ 40% |
| Impact | Applications really sent | ≥ 60 |
| Impact | Interview rate | Reported, no target |

We report the interview rate without claiming we caused it, since a pilot this size cannot prove that.

### Cost estimate

**Constraint: spend as little as possible.** So we start with small models everywhere and pay for a better one only where a test shows it is needed.

**With the agreed free allowance, we expect about $18 through the April pilot:** $8 for benchmark runs, $5.60 for 120 free applications, $2.40 for cloud testing and $2 for reading 40 students' repos. Free usage stops at $10, so the most it can reach is about $20 unless testing costs more than planned.

The comparison below shows how model choice would change the cost if we paid for everything. It uses assumed token counts:

| Setup | Per application | Total | If tokens are double |
|---|---:|---:|---:|
| **Small models everywhere (chosen)** | **$0.05** | **$26** | **$51** |
| Writer at $1 / $5 | $0.12 | $55 | $109 |
| Writer at $2 / $10 | $0.19 | $82 | $164 |
| Writer and verifier at $2 / $10 | $0.48 | $178 | $356 |

Each total covers 150 test applications, 160 pilot applications, indexing for 60 students, 40 small-model benchmark runs, and a few benchmark runs on a $2 / $10 model in the dearer setups. We replace these with measured costs in Phase 1.

Everything else is planned at $0:

| Item | How it stays free | Limit to watch |
|---|---|---|
| Hosting | Azure's free monthly amount | About 100 hours awake a month; about $4 at 6 hours a day |
| Database | Neon free plan | 1 GB |
| Tracing | Langfuse free plan | 50,000 units a month |
| Web search | Tavily, 1,000 credits a month | 120 free applications use about 480 basic searches. Own-key users share this limit; when it runs out, users paste company details themselves |
| Code, CI, container images | GitHub, public repository | – |
| Domain | Use the free Azure address | About $10–15 a year if we want our own |

**Spending rules:** prepaid credit only with auto-reload off, a limit per application and per student, saved company research so nobody pays for it twice, and no paid model upgrade without a benchmark result.

## 6. Roadmap

The dates assume about 10 hours a week. They are set by the human work: labelling, reviewing and waiting for users. Exam weeks do not count: when exams fall inside a phase, later dates move by the same amount. Phase 1 already includes about two spare weeks.

| Phase | Dates | Work | Move on only if |
|---|---|---|---|
| **1. Verification core** | 23 Dec – 26 Jan | First 150 ClaimBench claims; evidence index; verifier; single-call baseline | Slip-through ≤ 5% on development data, and costs measured |
| **2. Full flow** | 27 Jan – 16 Feb | Intake, research, writer, approval pauses, basic UI, PDF export | The maintainer completes 5 real applications |
| **3. Production** | 17 Feb – 9 Mar | Deployment, tracing, limits, own API keys, security tests; finish ClaimBench | MVP verification targets met; no critical security issues |
| **4. Closed beta** | 10 – 30 Mar | 10 FAST students, weekly fixes; build and test private repo access | 7 of 10 finish without help, and at least 6 of 10 have 2+ usable repos |
| **5. FAST pilot** | April | The other 30 invites, passed on if unused after 7 days; private repos if their security tests pass; blind recruiter test | Adoption targets reviewed |
| **6. Launch** | May | v1.1 features, public ClaimBench, technical write-up | – |

- **Why verification comes first:** it is the riskiest part. If it doesn't work, we learn that in January.
- **Why April matters:** campus recruiting is active then. FAST Lahore hosted a [job fair in April 2025](https://pitb.gov.pk/node/10691). The 2027 date still needs confirming.
- **What could move it:** exams, and how quickly claims get labelled.

If time runs short, cut in this order: LinkedIn message, screenshot input, company research depth. Never cut ClaimBench.

## 7. GitHub setup

- Public repository with a licence, README, contribution guide and security policy
- `docs/` for plans and short decision records, one per major choice
- One issue per task, milestones that match the phases, small pull requests with CI required
- ClaimBench in its own folder with consent rules; no student data is ever committed
