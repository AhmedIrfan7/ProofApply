# Verifier

Checks whether a technology is really used in a repository at a fixed commit, and who wrote that code. It can also find the code that any other claim may be about. It uses no AI and has no runtime dependencies.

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

**A result is a place to look, not proof.** False claims get results as well. Deciding whether the code supports the claim is the next piece to build.

Known limits of the search:

- It matches words, not meaning. It misses code that uses different words from the claim.
- Python is split into functions and classes. JavaScript and other files are split every 40 lines.
- It skips installed packages, lock files and minified files, and lists files that it could not read.

## Answers

| Verdict | When |
|---|---|
| **verified** | The package is imported and used in code |
| **unsupported** | Never imported, imported but unused, only named in documents or dependency lists, or written by someone else |
| **could not check** | A file that may use it could not be read, it is imported with `*`, the history is incomplete, a local file has the same name as the package, the tool often runs without an import (such as pytest), or none of the commits match the person's addresses |

We never say "unsupported" about something we did not manage to look at.

## What does not count as use

An import on its own, a comment or string, a type annotation, code under `if False:`, a local variable with the same name, or packages installed inside the repo.

In notebooks, only Python code cells count. Text cells, saved outputs, shell commands and `!pip install` lines do not.

## Who wrote it

| Result | When |
|---|---|
| **built** | At least half the commits to those files, and at least half the evidence lines |
| **contributed to** | Some of either |
| **not the author** | None, although the person has other commits in the repo |
| **not in the history** | No commit in the repo matches the addresses given |

The one-half limit is a starting point, to be tuned on ClaimBench.

Code that was copied or moved from another Python file in the repo still belongs to the person who first wrote it. This also means you keep the credit when a teammate moves your code.

In notebooks, a line belongs to the commit that first added its text. Running a notebook again, saving it in another format or copying it does not change that.

## Known limits

- Reads Python files and Python notebooks only. If a JavaScript file imports the package, the answer is "could not check".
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
