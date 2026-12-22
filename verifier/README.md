# Verifier

Checks whether a technology is really used in a repository at a fixed commit, and who wrote that code. It uses no AI and has no runtime dependencies.

## Try it

You need [uv](https://docs.astral.sh/uv/) and Git.

```bash
cd verifier
uv run proofapply-check https://github.com/OWNER/REPO LangGraph --email you@example.com
```

Give `--email` once for each address the person commits with. `--github-login` also matches GitHub's private `noreply` addresses. Add `--json` for the full result. A local folder works too. Copies of GitHub repos are deleted as soon as the check ends.

## Answers

| Verdict | When |
|---|---|
| **verified** | The package is imported and used in code |
| **unsupported** | Never imported, imported but unused, only named in documents or dependency lists, or written by someone else |
| **could not check** | A file that may use it could not be read, it is imported with `*`, the history is incomplete, a local file has the same name as the package, or none of the commits match the person's addresses |

We never say "unsupported" about something we did not manage to look at.

## What does not count as use

An import on its own, a comment or string, a type annotation, code under `if False:`, a local variable with the same name, or packages installed inside the repo.

## Who wrote it

| Result | When |
|---|---|
| **built** | At least half the commits to those files, and at least half the evidence lines |
| **contributed to** | Some of either |
| **not the author** | None, although the person has other commits in the repo |
| **not in the history** | No commit in the repo matches the addresses given |

The one-half limit is a starting point, to be tuned on ClaimBench.

## Known limits

- Reads Python only. If a notebook or JavaScript file imports the package, the answer is "could not check".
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
