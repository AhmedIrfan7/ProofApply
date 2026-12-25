# Contributing

**The most useful thing you can send us is a claim that the check got wrong.** Use the form [The check was wrong](https://github.com/AhmedIrfan7/ProofApply/issues/new?template=wrong-claim.yml). Feedback on the [plan](docs/plan.md) and [decisions](docs/decisions.md) helps too.

## Before you start

Open an issue first, so we can agree on the approach. Keep pull requests small, with one issue each.

## Run the checks

You need [uv](https://docs.astral.sh/uv/) and Git. Each Python folder (`verifier`, `app`, `claimbench`, `mcp-server`) has the same commands:

```bash
cd verifier
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

No test needs an AI model or the internet. In `app`, the tests of the hosted version are skipped without a Postgres database. To run them too:

```bash
docker run -d --name proofapply-test -p 127.0.0.1:55432:5432 -e POSTGRES_PASSWORD=test postgres:17-alpine
PROOFAPPLY_TEST_DATABASE=postgresql://postgres:test@127.0.0.1:55432/postgres uv run --extra hosted pytest
```

For the website, run `npm ci`, `npx tsc --noEmit` and `npm run build` in `web`.

If you change how claims are checked, also run [ClaimBench](claimbench/README.md) before and after, and write both results in the pull request.

## Rules we do not bend

1. **Never invent a claim.** Anything that writes text for a user must go through the claim checks.
2. **Only code rules approve an export.** An LLM can flag or suggest a verdict, never approve.
3. **Never commit personal data.** No CVs, no student data and no API keys, including in tests. Use made-up examples.
4. **Never run code from a user's repo.** It is only read.
5. **Keep verification independent.** It must not import LangGraph, Azure or any LLM provider's SDK directly.

## Changing a decision

Open an issue that names the decision, such as D7, and says what has changed since it was made. If we agree, the pull request updates [decisions.md](docs/decisions.md) too.
