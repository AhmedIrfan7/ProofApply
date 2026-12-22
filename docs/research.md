# ProofApply: Research

Snapshot: 22 December 2026. Prices, versions and star counts change; re-check before relying on them.

## 1. What employers ask for

### Method

We counted skill mentions in the full text of live postings from the public [freehire API](https://freehire.me/docs/api.md), matching with regular expressions and removing duplicates by title and company.

| Sample | Postings | Posted |
|---|---|---|
| Global: category "AI engineering", fresh | 940 | 19–22 Dec 2026 |
| Pakistan: category "AI engineering", all open | 162 | Aug 2025 – 22 Dec 2026 |

Limits: one aggregator, one snapshot, English patterns on some non-English postings (so global figures lean low), and a small Pakistan sample. Use the figures for ranking, not precision.

### Results

| Skill | Global | Pakistan | In ProofApply? |
|---|---:|---:|---|
| Python | 60% | 69% | Core |
| Agents (any mention) | 60% | 69% | Core |
| RAG / retrieval | 41% | 47% | Evidence retrieval |
| Azure | 27% | 38% | Chosen host |
| CI/CD | 27% | 22% | From the first commit |
| LLM evaluation | 26% | 40% | **Main showcase** |
| Docker / containers | 24% | 25% | Yes |
| AWS | 23% | 34% | Alternative host |
| Observability / tracing | 21% | 20% | Yes |
| Claude / Anthropic | 21% | 31% | One of two providers |
| LangChain | 19% | 21% | Only through LangGraph |
| LangGraph | 18% | 20% | Chosen orchestrator |
| Kubernetes | 17% | 15% | No, not justified |
| MCP | 17% | 15% | v1.1, as a server |
| Guardrails | 16% | 14% | The claim gate |
| GCP | 15% | 28% | Alternative host |
| FastAPI | 10% | 14% | Yes |
| Fine-tuning | 9% | 20% | No |
| Human-in-the-loop | 7% | 10% | Yes |
| Prompt injection / AI security | 6% | 4% | Yes |
| CrewAI | 4% | 8% | No |
| Pydantic AI | 1% | 0% | Alternative considered |

### What this means for the project

- **Evaluation deserves the most effort.** It appears in 26% of global and 40% of Pakistani postings, more than any single agent framework.
- **Production skills matter more than frameworks.** LangGraph is the most requested framework, yet over 80% of postings never name it.
- **Most roles are not entry level.** Where a minimum was stated, the median was 4 years globally and 3 in Pakistan. About 28% (global) and 35% (Pakistan) asked for 2 years or less. Students need stronger evidence than a list of skills.

## 2. The market problem

- 65% of hiring managers told [Robert Half](https://press.roberthalf.com/2026-03-10-Robert-Half-survey-67-of-HR-leaders-report-AI-generated-applications-are-slowing-hiring) that the surge in applications, many of them AI-assisted, has made skills harder to verify (2,000+ US hiring managers, fielded November 2025).
- 90% of US employers told [Greenhouse](https://www.greenhouse.com/newsroom/nine-in-ten-employers-believe-theyve-turned-away-real-candidates-as-ai-floods-job-applications) they believe they have rejected real candidates whose applications looked fake or AI-generated. 49% have seen applicants claim skills they lack.

Both companies sell hiring services. The direction is credible; the exact numbers deserve some caution.

**Implication:** another tool that writes more applications adds to the problem. A tool that makes claims checkable addresses it.

## 3. Competitors

We read product pages, READMEs and reviews. We did not run these products.

### Open source

| Product | Traction | Handling of truth | Gap |
|---|---|---|---|
| [career-ops](https://github.com/santifer/career-ops) | 90,030 stars | Blocks a CV PDF whose numbers or facts are missing from your CV or notes; never submits for you | Checks against what *you wrote*, not your code. Designed around an AI coding CLI |
| [AIHawk](https://github.com/feder-cr/Jobs_Applier_AI_Agent_AIHawk) | 32,925 stars | README describes no claim checking | Fills and submits applications in bulk after one approval |
| [Resume-Matcher](https://github.com/srbhr/Resume-Matcher) | 29,679 stars | Uses facts only when the user supplied them | No code evidence |
| [freehire](https://freehire.me) | 4,095 stars, Pro $9/month | Refuses CV edits that don't cite an entry in an "experience bank" | Tracks who said it, not whether it is true |
| [evidence-grounded-resume-generator](https://github.com/cristofima/evidence-grounded-resume-generator) | 1 star, created 13 Dec 2026 | **Closest to our idea.** Every bullet cites commits or PRs and a deterministic gate blocks export | Command line plus a local review UI. Relies on commit and PR text, which students often lack |
| [Refile, formerly Resumetrics](https://github.com/Van5hdeep/RESUMETRICS) | 0 stars, hosted | Blocks new numbers and employers; shows each skill's share of your GitHub code | Works per skill, not per claim |
| [ProofEngine](https://github.com/Ashwin-619/AI-resume-enhancer) | Small | Grounds claims in repo metadata, languages and the README | Trusts the README, which is the candidate's own claim |

### Commercial

| Product | Price | Notes |
|---|---|---|
| [Simplify+](https://simplify.jobs) | About $40/month | Autofill is free |
| Teal+ | About $29 per 30 days | Resume builder and tracker |
| Huntr Pro | About $40/month | Tracker |
| LazyApply | $99–$999/year | Auto-apply |

Prices come from [third-party comparisons](https://www.toolworthy.ai/blog/best-ai-job-application-tools) that sometimes disagree.

### Conclusions

1. **"CV claims backed by GitHub" is not unique.** At least three open-source projects check CVs against GitHub data, one of them nine days old, and [others](https://resummit.vercel.app/) generate CVs from it. Expect more.
2. **We found nobody doing all three of these:** checking claims against code at a pinned commit, checking that the candidate wrote that code, and publishing a measured error rate.
3. **career-ops is a potential distribution channel.** An MCP server that verifies claims could serve its users instead of competing for them.

### A useful data point on multi-agent design

The evidence-grounded project compared one LLM call against a multi-step workflow on the same inputs. In its latest run the single call was clean on the first pass 96% of the time and the workflow 84%. In an earlier run the workflow used about four times the input tokens. Its author calls the results not statistically meaningful, and the workflow did meet two expectations the single call missed. Even so, we should have to *prove* that extra agents help.

## 4. Testing the idea on real repositories

We checked sample claims by hand against three public student repositories. This shows what the verifier has to handle.

| Claim | Evidence | Fair verdict |
|---|---|---|
| "Built a multi-agent orchestrator with LangGraph" (repo A) | `StateGraph` is imported and built, and nearly all commits are the candidate's | **Verified** |
| "Implemented tenant isolation with Postgres row-level security" (repo A) | `ENABLE ROW LEVEL SECURITY` in a migration | **Verified** |
| "Built a 7-agent AI system" (repo B) | Seven functions exist, but only one calls an LLM | **Reword:** "seven automated checks, one LLM-based" |
| "Used LangGraph" (repo B) | Named in the docs and dependency list, but no Python file imports it | **Unsupported** |
| "Built iteratively over time" (repo C) | One commit in total | **Cannot verify from history** |

What this teaches us:

- **A README is a claim, not proof.** So is a dependency list. Only imported and used code counts as strong evidence.
- **Commit history is a weak signal for student work.** Whole projects often land within a few days, so tools that rely on commit messages will struggle.
- **Code existing does not prove the candidate understands it.** With AI-assisted coding this is the hardest question, and interviewers will ask it.

## 5. Platform constraints

| Constraint | Consequence |
|---|---|
| [LinkedIn prohibits](https://www.linkedin.com/help/linkedin/answer/a1341387) third-party tools that automate activity on its site | We generate text; the user copies and sends it. Permanently |
| [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes): `gmail.send` is sensitive, while `gmail.compose` (drafts) is restricted | Creating drafts needs *stricter* review than sending. The MVP uses copy and `mailto:`; `gmail.send` comes later |
| Unverified Google apps are [capped at 100 new users](https://support.google.com/cloud/answer/7454865) | Fine for a pilot; start verification before growth |
| [GitHub](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) allows 60 requests/hour unauthenticated, 5,000 per signed-in user | Require GitHub sign-in, even for public repositories |
| Pakistan is listed as supported by [Anthropic](https://www.anthropic.com/supported-countries), [OpenAI](https://developers.openai.com/api/docs/supported-countries) and [Gemini](https://ai.google.dev/gemini-api/docs/available-regions) | No access blocker |
| Gemini's [free tier](https://aistudio.google.com/docs/pricing) uses your data to improve products | Never send student CVs through it. Fine for synthetic tests |

## 6. Technology findings

### Agent frameworks

| Option | Version | Durable pause for approval | In postings (global) | Fit |
|---|---|---|---:|---|
| **LangGraph** | 1.3.5 | Postgres checkpointer with `interrupt()` | 18% | **Chosen.** Most requested, and familiar |
| Pydantic AI + DBOS | 2.83.0 / 3.9.0 | Strong, runs on Postgres | 1% | Cleanest engineering, rarely requested |
| OpenAI Agents SDK | 0.29.0 | Through integrations | 1% | Still pre-1.0 |
| Google ADK | 1.40.0 | Built in | 2% | Strongest on Google Cloud |
| CrewAI | 1.15.54 | Not assessed in depth | 4% | Low demand, no clear advantage for us |

One LangGraph trap: after an approval pause, the [whole node runs again from its start](https://docs.langchain.com/oss/python/langgraph/durable-execution). Approval steps must sit in their own node, and side effects must be safe to repeat.

### LLM prices (USD per million tokens, input / output)

| Tier | [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing) | [OpenAI](https://developers.openai.com/api/docs/pricing) | [Google](https://aistudio.google.com/docs/pricing) |
|---|---|---|---|
| Small | Haiku 5.5: 0.10 / 0.50 | gpt-6-luna: 0.10 / 0.50 | 3.1 Flash-Lite: 0.25 / 1.50 |
| Middle | Sonnet 5.6: 2 / 10 | gpt-6.1-terra: 1 / 5; gpt-6.2-sol: 2 / 10 | 3.8 Flash: 1.50 / 7.50 from 1 Jan 2027 |
| Large | Opus 5.6: 4 / 20 | gpt-6.3-astra: 8 / 40 | Gemini 4 Carbon: 4 / 20 |

Web search costs about $0.01 per search from Anthropic or OpenAI. Tavily includes [1,000 free credits a month](https://docs.tavily.com/documentation/api-credits.md).

**Avoid LiteLLM as the provider layer.** Malicious versions were [published on PyPI in March 2026](https://snyk.io/articles/poisoned-security-scanner-backdooring-litellm). We only need two providers, so a small interface of our own is safer.

### MCP

The [2026-07-28 revision](https://blog.modelcontextprotocol.io/posts/2026-07-28/) made the protocol stateless and deprecated the old HTTP+SSE transport. Many tutorials are now out of date, so build against the new version.

### Prompt injection

Current guidance limits what a compromised model can *do*, because detection alone is not reliable. We should follow [Design Patterns for Securing LLM Agents](https://arxiv.org/abs/2506.08837) and the [OWASP Top 10 for Agentic Applications](https://genai.owasp.org/top-10-for-agentic-applications-2026/).

### Private repository access

- **GitHub:** the older [`repo` permission](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps) gives read and write access to all private repos. A [GitHub App](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/differences-between-github-apps-and-oauth-apps) can be read-only, limited to [chosen repos](https://docs.github.com/en/apps/using-github-apps/installing-a-github-app-from-a-third-party), and uses tokens that [expire after 1 hour](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app).
- **LLM providers:** neither [Anthropic](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training) nor [OpenAI](https://developers.openai.com/api/docs/guides/your-data) trains on API data by default. Both keep it for up to 30 days, with exceptions ([Anthropic](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)).

### Hosting

| Option | Cost for a pilot | Card needed? | In postings (global / PK) | Notes |
|---|---|---|---|---|
| **Azure Container Apps** | [Free monthly grant](https://azure.microsoft.com/en-us/pricing/details/container-apps/): 180,000 vCPU-seconds and 360,000 GiB-seconds | Yes | 27% / 38% | **Chosen.** No [hard spending limit](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit) on pay-as-you-go |
| Google Cloud Run | [Similar free tier](https://cloud.google.com/run/pricing) | Billing account | 15% / 28% | Simplest developer experience |
| AWS | Not priced here | Not checked | 23% / 34% | More setup work |
| Single VPS | Not priced here | Usually | – | Simple, but less like production cloud work |

- **Database:** [Neon](https://neon.com/pricing) Postgres is free up to 1 GB per project. Supabase's free tier pauses after a week without activity.
- **Tracing:** [Langfuse Cloud](https://langfuse.com/pricing) is free up to 50,000 units a month with no card. It also lists $2,000 in credits for students and researchers.
