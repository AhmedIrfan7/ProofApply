# ProofApply

**Job applications you can defend in an interview.**

ProofApply reads a job post, researches the company, and drafts a tailored CV, email and LinkedIn message. Every technical claim links to your code or is labelled self-reported.

> **Status: early development.** The first piece, a [checker for technology claims](verifier/README.md), works from the command line, and a first version of the check for all other claims works with an AI model on your own computer. The app itself does not exist yet. Closed beta planned for March 2027.

## Why

AI makes it easy to write a CV that sounds impressive and hard to know whether it is true. ProofApply checks each technical claim against your actual code, and tells you which ones you cannot back up.

## How claims are checked

| Verdict | Meaning | In your CV? |
|---|---|---|
| **Verified** | Your code supports it | Yes, linked to the file, line and commit |
| **Verified (private)** | Code in a private repo supports it | Yes, labelled as private |
| **Documented** | Only a README says so | Only with softer wording, if you confirm |
| **Self-reported** | You say so | Yes, labelled |
| **Unsupported** | No evidence, or contradicted | Blocked |

A README or a dependency list never counts as proof. An LLM can flag a claim, but only code rules can approve an export.

## How often is it wrong?

**Being measured.** AI checking makes mistakes, so we are building [ClaimBench](claimbench/README.md), a labelled test set, and will publish the error rate whatever it turns out to be.

## What it will never do

- Send anything for you. You copy it, or open it in your own mail app
- Apply to jobs in bulk or automate LinkedIn
- Run the code in your repos
- Train AI models on your data

## Roadmap

| Phase | Planned dates |
|---|---|
| Verification core and first ClaimBench claims | Until 26 January 2027 |
| Full application flow | 16 February |
| Production, security tests | 9 March |
| Closed beta: 10 FAST students, public repos | 10–30 March |
| Pilot: 40 students, private repos if security tests pass | April |
| Public launch, local mode with Ollama, MCP server | May |

## Documents

- [Plan](docs/plan.md): architecture, security, targets and costs
- [Decisions](docs/decisions.md): what we chose and what we rejected
- [Research](docs/research.md): job postings, competitors and technology

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems as described in [SECURITY.md](SECURITY.md).

## Licence

[Apache-2.0](LICENSE)
