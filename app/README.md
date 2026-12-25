# App

Turns a job post and your public GitHub projects into a CV, an email, a LinkedIn message and an evidence report. Use it as a [website on your own computer](#as-a-website) or [from the command line](#from-the-command-line).

## Before you start

You need [uv](https://docs.astral.sh/uv/), Git and [Ollama](https://ollama.com) with a model:

```bash
ollama pull gemma4:e4b
```

By default, Ollama gives a model too little room for our questions about code. So the app saves the model a second time as `proofapply-gemma4:e4b`, with room for 16,384 tokens. Both share one file, so this takes no extra space. `ollama rm proofapply-gemma4:e4b` removes it.

One application takes about 3 to 5 minutes with `gemma4:e4b` on a laptop graphics card.

## As a website

You also need Node.js 24 or newer. Start the app and open the address it prints:

```bash
cd app
uv run proofapply serve
```

The first start builds the pages. Later starts only do that if the code of the pages has changed. To use another model that Ollama has, add `--model` and its name.

Your work is saved in `proofapply.db`, so you can close the page and come back. The start page lists your applications. There you can note which ones you sent and what came of them, or delete one. Deleting removes its text from the file too.

**This is for one person on their own computer.** It has no sign-in, so it only answers requests from the same computer. To run it for other people, use the [hosted version](../docs/hosting.md).

### Screenshots of a job post

Many jobs are only posted as a picture. Paste a screenshot into the job post field, or choose one or more files. The app turns them into text, and **you check that text before anything else happens**. Long screenshots are cut into at most 8 readable parts in your browser, which also removes hidden details such as the place where a photo was taken.

This needs a model that can read pictures, such as `gemma4:e4b`.

### Company research

With a free key from [Tavily](https://tavily.com), the app also reads about the company on the web. Copy `.env.example` to `.env` in the main folder, add the key, and start the app like this:

```bash
uv run --env-file ../.env proofapply serve
```

One application uses at most 4 of the 1,000 free searches a month. Without a key, the app only uses what the job post says about the company.

## From the command line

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
uv run proofapply draft --job job.txt --profile me.toml --repo https://github.com/OWNER/REPO --out my-application
```

```bash
uv run proofapply review my-application
```

```bash
uv run proofapply export my-application
```

Give `--repo` up to 8 times.

## Other models

`--url` accepts a paid service that understands the OpenAI "chat completions" format, with its key as `PROOFAPPLY_API_KEY` in the same `.env` file. `--judge-model` and `--judge-url` let a different model check the claims. **With a paid service, parts of your code and the job post are sent to it.**

## How it works

| Step | Who does it | What it may do |
|---|---|---|
| Read a screenshot | One AI call for each part | Copy the text. You correct it |
| Read the job post | One AI call | List needs, each with words that really are in the post |
| Find technologies | Fixed rules | Confirm that a technology is used in code you worked on |
| Find claims | An AI agent | Read what your projects say about themselves, search your code and suggest claims. It cannot browse the web |
| Check claims | The [verifier](../verifier/README.md) | Turn claims down, with fixed rules after the AI model |
| Read about the company | An AI agent | Search the web, at most 4 times. It never sees your details or your code |
| Match claims to needs | One AI call | Say which claim shows which need. You see every match |
| Choose claims | One AI call | Pick from claims that passed. It cannot write or change one |
| Approve | You | Say yes or no to every claim |
| Export | Fixed rules | Write the files, only if you approved every claim in them |
| Write another version | One AI call | Choose again from the claims that passed. What you turned down stays out |

- **A README gives ideas, never proof.** The agent first reads what each project says it is for, so that your application starts with that and not with a detail. Every claim still has to be shown by code.
- **What we checked is what the employer reads.** Claims go into the CV, email and message word for word. Only the first letter may become small, to fit into a sentence.
- **Claims say what the code does, not how good it is.** Fixed rules cut endings such as "to ensure reliability" and words such as "advanced", because code cannot prove them. They also drop a claim that repeats another one.
- **Fixed rules write the rest of the CV.** The technologies of each project come from its code, and the months are those of your first and last commit. A repository called `hr_resume_screening` appears as "HR Resume Screening".
- **An approval expires** if the claim, its evidence or its result changes.
- **One sentence is written freely:** the opening of the email. It may only talk about the job and the company. If it mentions you, a number or a technology, the model gets one more try, and then it is left out. You decide whether to keep it, and nothing is exported before you have.
- **Facts about the company keep their source.** Each one comes with a link and the exact words it is based on. Fixed rules check that these words are on the page and that the fact adds no name or number to them. Companies can share a name, so open the links.
- **The CV fits on one page if it can.** A long one gets slightly smaller letters. If that is not enough, it has two pages.
- **The check takes its time.** A model on your own computer may think before it judges a claim, because it then makes fewer mistakes. It answers at once when it searches your code, which saves a third of the time.
- **You have the last say about what goes in.** The writer often leaves out claims that passed. You see them too, and can add any that matter to you.
- **You can prepare for the interview.** Under each claim you see questions that an interviewer could ask. Fixed rules choose them.
- **You see the gaps.** The app lists what the job asks for that your application does not show, and what shows the rest.
- **Nothing is sent.** You copy the texts yourself.
- Copies of your repositories are deleted when the draft is ready.
- **Projects are read in a separate process** with limits on memory and time, so a file made to break the reader cannot stop the app. This is for the website. Windows has no such limits, and macOS ignores the one for memory.

## Known limits

- **No model has been tested enough yet**, so every claim says "check this yourself". Read each one before you approve it.
- Education, experience and other skills are what you state. The evidence report says so.
- Web pages about a company can be old or wrong. The app shows you the source, but it cannot know whether the source is right.
- Only public GitHub repositories work.

## Development

```bash
uv sync --extra hosted
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

The tests of the hosted version need a Postgres that holds nothing important, because they empty its tables:

```bash
docker run --rm -d --name proofapply-test-db -e POSTGRES_PASSWORD=test -p 127.0.0.1:55432:5432 postgres:17
```

```bash
PROOFAPPLY_TEST_DATABASE=postgresql://postgres:test@127.0.0.1:55432/postgres uv run pytest
```

Without this setting, they are skipped.
