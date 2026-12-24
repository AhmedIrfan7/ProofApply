# App

Turns a job post and your public GitHub projects into a CV, an email, a LinkedIn message and an evidence report. It works from the command line for now. The website comes next.

## Try it

You need [uv](https://docs.astral.sh/uv/), Git and [Ollama](https://ollama.com) with a model such as `gemma4:e4b`. Start Ollama with enough room for the code:

```bash
OLLAMA_CONTEXT_LENGTH=16384 ollama serve
```

Save the job post as `job.txt`, and describe yourself in `me.toml`:

```toml
name = "Sara Khan"
email = "sara@example.com"
location = "Islamabad"
links = ["https://github.com/sara"]
other_skills = ["Urdu", "English"]

# These find your commits. They never appear in your CV.
github_login = "sara"
commit_emails = ["sara@example.com"]

[[education]]
title = "BS Computer Science"
place = "FAST-NUCES Islamabad"
dates = "2023 - 2027"

[[experience]]
title = "Teaching assistant"
place = "FAST-NUCES Islamabad"
dates = "2026"
details = ["Helped with weekly programming labs"]
```

Then run three steps:

```bash
cd app
uv run proofapply draft --job job.txt --profile me.toml --repo https://github.com/OWNER/REPO --model gemma4:e4b --out my-application
```

```bash
uv run proofapply review my-application
```

```bash
uv run proofapply export my-application
```

Give `--repo` up to 8 times. `--url` accepts a paid service that understands the OpenAI "chat completions" format, with its key in the `PROOFAPPLY_API_KEY` environment variable. `--judge-model` and `--judge-url` let a different model check the claims. **With a paid service, parts of your code and the job post are sent to it.**

## How it works

| Step | Who does it | What it may do |
|---|---|---|
| Read the job post | One AI call | List needs, each with words that really are in the post |
| Find technologies | Fixed rules | Confirm that a technology is used in code you worked on |
| Find claims | An AI agent | Search your code and suggest claims. It cannot browse the web |
| Check claims | The [verifier](../verifier/README.md) | Turn claims down, with fixed rules after the AI model |
| Choose claims | One AI call | Pick from claims that passed. It cannot write or change one |
| Approve | You | Say yes or no to every claim |
| Export | Fixed rules | Write the files, only if you approved every claim in them |

- **What we checked is what the employer reads.** Claims go into the CV, email and message word for word.
- **An approval expires** if the claim, its evidence or its result changes.
- **One sentence is written freely:** the opening of the email. It may only talk about the job. If it mentions you, a number or a technology, it is left out.
- **Nothing is sent.** You copy the texts yourself.
- Copies of your repositories are deleted when the draft is ready.

## Known limits

- **No model has been tested enough yet**, so every claim says "check this yourself". Read each one before you approve it.
- Education, experience and other skills are what you state. The evidence report says so.
- It does not research the company yet.
- Only public GitHub repositories work.

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```
