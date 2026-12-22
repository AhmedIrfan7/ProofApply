# Contributing

The project is at an early stage. Feedback on the [plan](docs/plan.md) and [decisions](docs/decisions.md) is as useful as code.

## Before you start

Open an issue first, so we can agree on the approach. Keep pull requests small, with one issue each.

## Rules we do not bend

1. **Never invent a claim.** Anything that writes text for a user must go through the claim checks.
2. **Only code rules approve an export.** An LLM can flag or suggest a verdict, never approve.
3. **Never commit personal data.** No CVs, no student data and no API keys, including in tests. Use made-up examples.
4. **Never run code from a user's repo.** It is only read.
5. **Keep verification independent.** It must not import LangGraph, Azure or any LLM provider's SDK directly.

## Changing a decision

Open an issue that names the decision, such as D7, and says what has changed since it was made. If we agree, the pull request updates [decisions.md](docs/decisions.md) too.
