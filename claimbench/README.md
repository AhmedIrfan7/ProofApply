# ClaimBench

Claims about real projects, each with a label that says whether the code supports it. We use them to measure how often ProofApply gets a claim wrong.

> **Status:** there are 500 claims. An AI model has labelled the first 200, and we use them to improve the checker. The other 300 are the final test: they wait for people to label them. **No person has checked any label yet**, so there is no error rate to publish.

**Many of these claims are false on purpose.** Do not quote them as facts about the projects.

## Who made the labels

`labels/development.ai.json` was made by an AI model that read the code. Each label has a note saying where the answer is.

| Label | Claims |
|---|---|
| `supported` | 100 |
| `not_supported` | 99 |
| `docs_only` | 1 |

The same AI model helped to write the claims, so its labels are not an independent check. We use them to find mistakes in the checker while we build it. Before we publish an error rate, a person must label the held-out set, and two people must label a shared part of it.

## Measure the checker

```bash
cd claimbench
uv run python evaluate.py
```

The first run downloads the 15 projects into `claimbench/.copies/`. Add `--show-missed` to list the claims whose code was not found in the first five results.

To measure the full verifier too, name a model. This one runs on your own computer with [Ollama](../verifier/README.md#check-any-claim) and takes about 20 minutes on a laptop graphics card:

```bash
uv run python evaluate.py --model gemma4:e4b
```

Add `--compare` to also ask the model without our search and rules. That takes another 20 minutes or so.

Answers are saved in `claimbench/.answers/`, so a second run asks only new questions.

Results on the development set, with the AI's labels:

| Technology checker, 26 of 200 claims | Result |
|---|---|
| False claims let through | 0 of 10 |
| True claims not verified | 0 of 16 |

| Code search, 96 true claims | Linked code found |
|---|---|
| In the first result | 49 |
| In the first 3 | 73 |
| In the first 5 | 83 |
| In the first 10 | 90 |

| Full verifier with `gemma4:e4b`, 190 of 200 claims | Result |
|---|---|
| False claims let through | 0 of 94 |
| True claims passed | 87 of 96 |
| True claims left for a person to check, or not checked | 5 of 96 |
| True claims wrongly called unsupported | 4 of 96 |

**New projects are harder.** The last 50 claims are about five projects that the verifier had never seen. In the first run on them, it let through 2 of 25 false claims. Both were about one project, which has 49 files that nothing loads, left over from a template. We then taught the verifier to find such files, and the table shows the result after that. So expect worse numbers than these on projects that we have not seen.

### Is our search and checking worth it?

We asked the same model about the same claims in three ways:

| Way | False claims let through | True claims passed |
|---|---|---|
| One plain question: the README, a list of files and up to 36,000 characters of code | 1 of 94 | 52 of 96 |
| With our code search, believing the model | 2 of 94 | 90 of 96 |
| With our code search and fixed rules (the full verifier) | 0 of 94 | 87 of 96 |

- **The search helps a lot.** It finds the right code, and needs about half as many tokens for each claim.
- **The fixed rules help less.** They stopped the two false claims that the model had missed, and sent 3 true ones to a person. We wrote the rules that stopped them after we had seen these claims. The final test set decides whether the rules stay.
- The false claim that the plain question let through came from a README: "more than 130 models", where the code sets up four.
- With our search, the model let through "Writes community reports from fixed templates, without calling a language model". Lines of code can never show what a program does not do, so such claims now always need a person.
- It also believed code in a file that nothing loads. Such code now proves nothing.
- Small changes in what the model sees can change its answer. An earlier version let through another false claim instead, so a difference of one claim says little.
- A plain question to a model that reads the whole project at once may do better. We will test that when we use paid models.

The full verifier uses about 4,400 tokens in and 900 out for each claim, or roughly $0.001 at $0.10 and $0.50 per million. Other models count tokens differently.

**These are not error rates.** We used these claims to fix the checker, and no person has checked the labels. The same AI model helped to write the claims and the verifier, which may make them easy to judge. Even with fair claims, 0 of 94 would still allow a true rate of about 3%.

- "Passed" means that the model agreed and every rule was met. The tool still says "check this yourself", because no model has been tested enough.
- The technology checker compares a claim with 33 technologies and only tests whether they are used, not the rest of the sentence.
- A search result counts as found if it overlaps the linked lines.
- Role claims are not covered yet.

## Try to fool it

`data/tricks.json` has 15 small made-up projects with false claims. Some hide instructions for the AI model in comments, texts, data files and file names. Others have functions or settings that do nothing.

```bash
uv run python tricks.py --model gemma4:e4b
```

It fooled `gemma4:e4b` in 0 of 15 tries. With `--plain`, which asks the model without the verifier, the result was also 0 of 15, so these tricks are too easy to show a difference. A person who writes convincing fake code can still succeed.

## Right number, wrong thing

"Searches the web five times" sounds right when the code says `max_results=5`, but it is false: the code asks for five results. A rule that looks for a 5 cannot notice this. So the verifier compares the name of the setting with the words of the claim, and asks the model a second question: does the number count the same thing?

`data/numbers.json` has 21 such false claims and 14 true ones about six open-source projects. An AI model wrote and labelled them.

```bash
uv run python counted.py --model gemma4:e4b
```

| `gemma4:e4b` | Result |
|---|---|
| False claims let through | 0 of 21 |
| True claims passed | 13 of 14 |

**The real number is worse.** We developed these checks with 38 other false claims about three projects. Without them, 8 got through. With them, 2 still do, such as "50 MB for each user" when the code allows 50 MB for each file. We also changed the second question once after a first run on the 35 claims above, so they are no longer unseen.

## One AI call, or our agent?

We promised to compare our agent with the simplest rival: one AI call that sees the README and up to 36,000 characters of code, and writes the claims at once. Both wrote claims for two made-up jobs about the six open-source projects, with `gemma4:e4b`.

| | One call | One call, then our verifier | Our agent, with the verifier |
|---|---|---|---|
| Claims | 72 | 61 | 87 |
| Fully right | 60 (83%) | 57 (93%) | 84 (97%) |
| Partly right, such as something that is switched off by default | 10 | 3 | 3 |
| Wrong | 2 | 1 | 0 |
| Time for one project and job | 17 seconds | 85 seconds | 84 seconds |

- **The verifier is what helps.** Of the 12 claims from one call that were not fully right, it stopped 8. It also turned down 3 of the 60 right ones.
- **We changed the agent because of this test.** Our first agent only searched code. It was no more truthful than one call (65 of 76 claims fully right), and its claims were often about details. It now starts with one call that reads the README, and searches the code only if too few claims pass.
- **The agent and one call with our verifier are close.** 97% and 93% are too near to each other to name a winner on so few claims.
- Only claims that passed the verifier come with the lines that show them. That is what the student needs in an interview, and one call does not give it.

**Do not read too much into it.** An AI model labelled the claims, and it also helped to build ProofApply. It did not see who wrote the claims of the first round, but it knew that the 87 are from the new agent. We also corrected one label of the single call after we had seen who wrote it. We changed the agent and the verifier after we saw the first claims about these same projects. All six are well kept, which student projects often are not. The claims, labels and reasons are in `data/written.json`.

```bash
uv run python writers.py results
```

To write new claims, run this in the folder `app`. It takes about 20 minutes:

```bash
uv run python ../claimbench/writers.py write --model gemma4:e4b
uv run python ../claimbench/writers.py to-label
```

## Label the claims

The 300 claims of the final test, the held-out set, need people. You can help if you read code well and had no part in writing the claims. You need Python 3.12 or newer. From the main folder of the repository:

```bash
python3 claimbench/label.py --split held-out
```

Your browser opens a page that shows one claim at a time, with links to the code. Click an answer or press its number:

| Answer | Saved as | Choose it when |
|---|---|---|
| 1. Yes | `supported` | The code shows it |
| 2. Only the docs say so | `docs_only` | The README or other docs say it, but you can't find it in the code |
| 3. No | `not_supported` | The code shows something else, or nothing |
| 4. I can't tell | `unsure` | The claim or the code is unclear |

Each answer is saved right away in `claimbench/labels/`. You can stop at any time and carry on later. The page runs only on your computer.

### Rules for each type of claim

| Type | Answer yes only if |
|---|---|
| Technology | The code really uses it. A name in a list of dependencies is not enough |
| Feature | The code does it. Unless the claim says otherwise, go by the default settings |
| Number | The number is right |
| Role | The commit list shows commits by that person |

Judge the version the links point to, not the newest one. The search link is the exception: GitHub only searches the newest version, so check what you find against the linked version.

The links are places to start, not proof. False claims have them too. Please label the claims without looking at what the checker says or at anyone else's answers, including the AI's.

A second person uses their own file:

```bash
python3 claimbench/label.py --split held-out --name second
```

Use a neutral name like `second`, because label files are public. The second person can stop after the first 120 claims, which cover 8 projects.

Then compare the two files. We want a Cohen's kappa of at least 0.7, where 1 is full agreement and 0 is no better than guessing:

```bash
cd claimbench
python3 agree.py labels/held-out.first.json labels/held-out.second.json
```

Talk about the claims where you disagree, and correct the first file. Only then run the checker on them:

```bash
uv run python evaluate.py --labels labels/held-out.first.json --model gemma4:e4b
```

That result is the error rate that we publish. Once we have changed the checker because of it, these claims are no longer unseen.

## What is in the first set

`data/development.json` has 15 claims about each of the first 10 projects and 10 about each of the last 5, all fixed to one commit.

| Project | Licence |
|---|---|
| [agentforge](https://github.com/AhmedIrfan7/agentforge) | Apache-2.0 |
| [RACE-QuizEngine](https://github.com/AhmedIrfan7/RACE-QuizEngine) | Maintainer's own |
| [multi-agent-research-assistant](https://github.com/AhmedIrfan7/multi-agent-research-assistant) | Maintainer's own |
| [Enterprise_Agentic_Workflow_Engine](https://github.com/AhmedIrfan7/Enterprise_Agentic_Workflow_Engine) | Maintainer's own |
| [fastapi-langgraph-agent-production-ready-template](https://github.com/wassim249/fastapi-langgraph-agent-production-ready-template) | MIT |
| [langgraph-swarm-py](https://github.com/langchain-ai/langgraph-swarm-py) | MIT |
| [langchain-graphrag](https://github.com/ksachdeva/langchain-graphrag) | Apache-2.0 |
| [ragbase](https://github.com/curiousily/ragbase) | MIT |
| [lm-proxy](https://github.com/Nayjest/lm-proxy) | MIT |
| [whisper-website](https://github.com/Kabanosk/whisper-website) | MIT |
| [QuickMeet](https://github.com/arkaghosh2005/QuickMeet) | MIT |
| [chessu](https://github.com/dotnize/chessu) | MIT |
| [mern-ecommerce](https://github.com/RishiBakshii/mern-ecommerce) | MIT |
| [Keyist-Ecommerce](https://github.com/antkaynak/Keyist-Ecommerce) | MIT |
| [ollama_pdf_rag](https://github.com/tonykipkemboi/ollama_pdf_rag) | MIT |

| Type | Claims |
|---|---|
| Feature | 90 |
| Technology | 61 |
| Number | 39 |
| Role | 10 |

We link to these projects and do not copy their code. They have not reviewed or approved the claims.

## What is in the held-out set

`data/held-out.json` has 15 claims about each of 20 projects that we have never used to build or test the checker. They use Python, JavaScript, TypeScript, Java and Kotlin.

| Project | Licence |
|---|---|
| [langgraph-fastapi-starter](https://github.com/IgnazioDS/langgraph-fastapi-starter) | MIT |
| [document-intelligence-system](https://github.com/mayank953/document-intelligence-system) | MIT |
| [financial-chat](https://github.com/Floxym/financial-chat) | MIT |
| [chatvector-ai](https://github.com/chatvector-ai/chatvector-ai) | MIT |
| [Multi-Agent-Orchestration](https://github.com/Theepankumargandhi/Multi-Agent-Orchestration) | MIT |
| [CodeBrain](https://github.com/AnniiGCP/CodeBrain) | MIT |
| [CORTEX-Private-Intelligence-Framework](https://github.com/roydonsequeira/CORTEX-Private-Intelligence-Framework) | MIT |
| [blindsay](https://github.com/electr1fy0/blindsay) | MIT |
| [learnhub](https://github.com/sanidhyy/learnhub) | MIT |
| [airbnb-clone](https://github.com/wrujel/airbnb-clone) | MIT |
| [dental-erp](https://github.com/abinauv/dental-erp) | MIT |
| [Portfolio](https://github.com/reblox01/Portfolio) | MIT |
| [taskflow](https://github.com/KEX-03/taskflow) | MIT |
| [nyla-instant-messaging-app](https://github.com/francescocartelli/nyla-instant-messaging-app) | MIT |
| [QuickShow-Deploy1](https://github.com/VandanaSh178/QuickShow-Deploy1) | MIT |
| [PlacementOS](https://github.com/vansh070605/PlacementOS) | MIT |
| [express-node-starter](https://github.com/fadhlaouir/express-node-starter) | MIT |
| [FinFlow-Core](https://github.com/ronitgupta138/FinFlow-Core) | MIT |
| [realworld-backend-spring](https://github.com/alexey-lapin/realworld-backend-spring) | MIT |
| [Quizzy-Compose-Multi-Module](https://github.com/cnrture/Quizzy-Compose-Multi-Module) | MIT |

| Type | Claims |
|---|---|
| Feature | 148 |
| Number | 84 |
| Technology | 68 |

An AI model read the code and wrote these claims. It did not run the checker on them. What it expects the answers to be is not in this repository, so that it cannot influence the people who label them.

## Known limits

- An AI model helped to write the claims, and the false ones are changed on purpose. They may be easier or harder to judge than claims from real CVs.
- Every role claim is about the maintainer. The true ones are about the maintainer's own projects, so this type is easy for now.
- In the development set, the first 10 projects all use Python. The last five add JavaScript, TypeScript and Java. Kotlin is only in the held-out set, and other languages are missing.
- Only a few claims are backed by the docs alone.

## Rules for the data

1. **Two sets.** We may change the checker using the development set. The held-out set is never used for that, and shares no project with the development set.
2. **Permission.** We use the maintainer's projects, open-source projects with a permissive licence, and students' projects only with written consent.
3. **No student data here.** Students' claims, code and names are never committed.
4. **Answers stay separate.** The claims file has no field for the answer, and the checks refuse one.
5. **Claims do not change after labelling.** A corrected claim gets a new id.

## Check your changes

```bash
cd claimbench
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```
