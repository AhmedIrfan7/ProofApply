# Verifier

Checks whether a technology is really used in a repository at a fixed commit, and who wrote that code. It can also find the code that any other claim may be about, and check that claim with an AI model and fixed rules. It has no runtime dependencies.

## Try it

You need [uv](https://docs.astral.sh/uv/) and Git.

```bash
cd verifier
uv run proofapply-check https://github.com/OWNER/REPO LangGraph --email you@example.com
```

Give `--email` once for each address the person commits with. `--github-login` also matches GitHub's private `noreply` addresses. Add `--json` for the full result. A local folder works too. Copies of GitHub repos are deleted as soon as the check ends.

## Find the code behind a claim

```bash
uv run proofapply-find https://github.com/OWNER/REPO "Retries failed requests"
```

This lists the functions, classes, settings and notebook cells that share the most telling words with the claim, with links. Add `--docs` to search READMEs and other text too.

**A result is a place to look, not proof.** False claims get results as well.

Known limits of the search:

- It matches words, not meaning. It misses code that uses different words from the claim.
- Python is split into functions and classes. Other languages are cut where a block ends, at most 40 lines at a time, by counting braces.
- It skips installed packages, lock files and minified files, and lists files that it could not read.

## Check any claim

This step uses an AI model. For a free one on your own computer, install [Ollama](https://ollama.com) and start it with enough room for the code:

```bash
OLLAMA_CONTEXT_LENGTH=16384 ollama serve
```

```bash
uv run proofapply-verify https://github.com/OWNER/REPO "Retries failed requests three times" --model gemma4:e4b
```

Add `--uses LangGraph` if the claim names a technology we know, so that the code check runs first. Add `--email` or `--github-login` to check that the person wrote the code. `--url` accepts any https service that understands the OpenAI "chat completions" format, with its key in the `PROOFAPPLY_API_KEY` environment variable. **Parts of the code are then sent to that service.**

How it works:

1. The search picks up to 10 pieces of code. Comments, docstrings and READMEs are left out, and secrets we recognise are hidden.
2. The model says whether the code supports the claim, and must quote the lines that show it.
3. If the model says no or is unsure, it gets one more look, at the next 10 pieces.
4. Fixed rules check that answer. If the quoted lines miss a number or name from the claim, or are only tests or words, the model may add other lines once. The model can turn a claim down, but it can never approve one alone.
5. If the claim has a number, two more checks follow. The name of the setting may already show that it counts something else: `max_iterations=15` does not show 15 runs. Then the model gets a second question: does the number count the same thing, and for the same thing?
6. If you said whose claim it is, the Git history of the quoted lines must show that they wrote at least part of it.

| Answer | When |
|---|---|
| **verified** | The model agrees, every rule is met, and the model has been tested enough. **No model has yet, so this never appears** |
| **check this yourself** | The model agrees, but it is untested or a rule is not met |
| **unsupported** | The model found no code that does it, nothing in the code matches, a technology you named with `--uses` is not used, or someone else wrote the code |
| **could not check** | The model was unsure, quoted code that is not there, or gave an answer we could not read, some code files could not be read, or no commit matches the person's addresses |

The rules: at least one quoted line must exist, not all of them may be only words, only in tests or only in leftover files, every number in the claim must be in a quoted line of working code or be the size of a quoted list, and names such as GitHub or bcrypt must be in the quoted code. A number or name that only a test or a leftover file mentions does not count. Tests do count if the claim is about tests. A claim about a language model needs a sign of one, such as a prompt or the package of a provider: speech recognition with Whisper is no language model. A claim about what the program does not do, such as "without calling a language model", always needs a person, because lines of code cannot show it.

Words are what a project says about itself, not what it does. So these never count as working code: comments (also in a script that another program or an n8n workflow keeps as text), the text of web pages, descriptions, labels, sticky notes, printed messages, sentences in data and settings files, and TypeScript types. The model does not even see most of them.

Lists of packages, as in `package.json` or `requirements.txt`, do not count either. They say what was installed, not that anything uses it.

**Leftover files do not count.** Templates and AI tools often leave behind files that nothing loads. For JavaScript, TypeScript and Python we follow the imports from every file that can start by itself, such as a page, a script, a test, or a file that a settings file names. What we never reach is a leftover. When in doubt we treat a file as used: for example, if a project loads files whose names are only known when it runs, we look for no leftovers in it.

Known limits:

- **A person who writes code to fool the check can succeed.** The rules catch simple tricks. They cannot tell whether a function inside a used file is ever called.
- The model sees at most 20 pieces, so it can miss code that uses different words from the claim.
- The number rule is strict. "Five ways to split text" passes if the code lists five names in one place, but needs a person if it has five separate functions.
- A right number on the wrong thing can still pass. [ClaimBench](../claimbench/README.md#right-number-wrong-thing) shows how often we saw it.
- Hiding secrets is a safety net. It cannot find every secret.
- It looks at who wrote the quoted lines, not at who had the idea. See [who wrote it](#who-wrote-it).

## Answers of the technology check

| Verdict | When |
|---|---|
| **verified** | The package is imported and used in code |
| **check this yourself** | Used, but only in files that nothing in the project loads |
| **unsupported** | Never imported, imported but unused, only named in documents or dependency lists, or written by someone else |
| **could not check** | A file that may use it could not be read, it is imported with `*`, the history is incomplete, a local file has the same name as the package, the tool often runs without an import (such as pytest), or none of the commits match the person's addresses |

We never say "unsupported" about something we did not manage to look at.

## What counts as use

`uv run proofapply-check --help` lists about 220 technologies. Fixed rules decide, without any AI:

| Kind | Proof |
|---|---|
| Package in Python or a notebook | It is imported, and that import is used in working code |
| Package in JavaScript or TypeScript | It is imported, and that import is called, extended, or used as a tag or decorator. If the rules cannot tell, the answer is "could not check" |
| Language | A file with at least 15 lines of real code, or 20 for HTML and CSS and 10 for shell scripts. Libraries copied into the project, minified files and settings files do not count |
| Tool or framework without an import, such as Docker, GitHub Actions, Android or n8n | Lines that only it uses, in the right kind of file, such as `FROM` in a Dockerfile |

## What does not count as use

For a package: an import on its own, a comment or string, a type annotation, code under `if False:`, a local variable with the same name, or packages installed inside the repo.

In notebooks, only Python code cells count. Text cells, saved outputs, shell commands and `!pip install` lines do not.

## Who wrote it

| Result | When |
|---|---|
| **built** | At least half the commits to those files, and at least half the evidence lines |
| **contributed to** | Fewer, but at least one evidence line |
| **not the author** | No evidence line, although the person has other commits in the repo |
| **not in the history** | No commit in the repo matches the addresses given |

The one-half limit is a starting point, to be tuned on ClaimBench.

Changing other lines of the same file is not enough, and neither is moving a teammate's code or laying it out in a new way. If a claim names a technology we know, the person must also have written code that uses it.

Code that was copied or moved from another Python file in the repo still belongs to the person who first wrote it. This also means you keep the credit when a teammate moves your code.

In notebooks, a line belongs to the commit that first added its text. Running a notebook again, saving it in another format or copying it does not change that.

## Known limits

- Follows imports in Python, notebooks, JavaScript and TypeScript only. For JavaScript it uses rules for text, not a full parser, so it accepts only clear uses.
- A language counts when the person wrote it into the repo. The check cannot tell code made by a project template or an AI assistant from code written by hand.
- Git can treat a very similar older file as an earlier version of the same file, so commit counts can include that file's commits.
- Finds code copied or moved between Python files in the same repo, in blocks of at least 80 letters and digits. It cannot see shorter copies, code taken from another repo or from a file that was already deleted, or cells pasted from one existing notebook into another.
- Counts LangChain's own classes for FAISS, Chroma and Pinecone as use of those tools. Other wrappers, such as LangChain's OpenAI classes, do not count as use of the tool's own package.
- Knows the technologies listed by `uv run proofapply-check --help`. Anything else is an error, never a guess.
- Cannot tell whether a function that uses the package is ever called.
- Misses imports made with `importlib`.
- Git lets anyone type any author email, so authorship shows what the history says. The web app must use emails that GitHub has verified.
- Parses files in its own process. Before strangers' repos are checked on our server, this has to run in a separate process with memory and time limits.

## Development

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```
