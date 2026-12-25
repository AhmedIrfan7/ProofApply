# ProofApply

**Job applications you can defend in an interview.**

ProofApply reads a job post, your public GitHub projects and what the web says about the company. It drafts a one-page CV, an email and a LinkedIn message for that job. Every technical claim in them links to the lines of your code that show it, and you approve each one before anything is exported.

> **Status: early development.** You can use the [app](app/README.md) on your own computer today, with an AI model that also runs there. The version for many students is built but [not online yet](docs/hosting.md). The error rate is not measured yet, so read every claim before you use it. A closed beta is planned for March 2027.

## Why

AI makes it easy to write a CV that sounds impressive, and hard to know whether it is true. ProofApply checks each technical claim against your code, asks whether you can explain it, and tells you what the job wants that you cannot show.

## What you get

| | |
|---|---|
| `cv.pdf` | Each project shows its technologies, its dates and up to 6 checked claims |
| `email.txt`, `linkedin.txt` | Texts to copy. The app never sends anything |
| `evidence.pdf` | For every claim: the file, the lines and the commit, with links |
| On the page | Questions that an interviewer could ask about each claim, and the needs of the job that your application does not show |

You decide about every claim. Here, ProofApply looked at its own code for a made-up job:

<img src="docs/review.png" width="560" alt="The page where you review claims. Two claims about ProofApply, each with the lines of code that show it, a question that an interviewer could ask, and the buttons Yes, use it and No, leave it out.">

## Try it

You need [uv](https://docs.astral.sh/uv/), Git, Node.js 24 and [Ollama](https://ollama.com). It costs nothing, and your code stays on your computer.

```bash
ollama pull gemma4:e4b
```

```bash
OLLAMA_CONTEXT_LENGTH=16384 ollama serve
```

```bash
git clone https://github.com/AhmedIrfan7/ProofApply && cd ProofApply/web && npm ci && npm run build
```

```bash
cd ../app && uv run proofapply serve --model gemma4:e4b
```

If Ollama already runs, quit it first, so that it starts with the longer context. The [app guide](app/README.md) explains company research, other models and the command line.

## How it works

```mermaid
flowchart TD
    post([Job post: text or screenshot]) --> read[Read the needs of the job]
    read --> confirm{{You confirm the needs}}
    confirm --> research[Agent: read about the company]
    confirm --> search[Agent: read what your projects are for, search the code, suggest claims]
    search --> check[Verifier: an AI model compares, then fixed rules decide]
    check -- turned down, with the reason --> search
    check --> choose[Choose from the claims that passed]
    research --> choose
    choose --> approve{{You approve every claim}}
    approve --> files([CV, email, LinkedIn message, evidence])
```

- **The writer cannot make anything up.** It only chooses from checked claims, and these go into your CV word for word.
- **Fixed rules have the last word.** The quoted lines must exist, and they must be working code that you wrote. Numbers and names in the claim must be in them. A README, a comment, a page text, a sentence in a data file or a list of packages never counts.
- **The two agents are kept apart.** The one that reads the web never sees your code, and the one that reads your code cannot use the web.
- **Everything is tied to one commit**, so a link still shows the same lines next year.

What you add yourself, such as education or work experience, is marked as self-reported in the evidence.

## How often is it wrong?

**Being measured.** AI checking makes mistakes, so we are building [ClaimBench](claimbench/README.md), a labelled test set, and will publish the error rate whatever it turns out to be.

## What it will never do

- Send anything for you. You copy it, or open it in your own mail app
- Apply to jobs in bulk or automate LinkedIn
- Run the code in your repos
- Train AI models on your data

## What is in this repository

| Folder | What it does |
|---|---|
| [verifier](verifier/README.md) | Checks claims and technologies against a repository. Works on its own and needs no other packages |
| [app](app/README.md) | The agents, the writer, the files and the server |
| [web](web/README.md) | The website |
| [mcp-server](mcp-server/README.md) | Lets the AI tools you already use check claims about your code |
| [claimbench](claimbench/README.md) | 150 true and false claims about real projects, to measure the verifier |
| [infra](docs/hosting.md) | Sets up the hosted version |

## Roadmap

| Phase | Planned dates |
|---|---|
| Verification core and first ClaimBench claims | Built. A person still has to check the labels |
| Full application flow, MCP server | Built |
| Production, security tests | Until 9 March 2027 |
| Closed beta: 10 FAST students, public repos | 10–30 March |
| Pilot: 40 students, private repos if security tests pass | April |
| Public launch | May |

## Documents

- [Plan](docs/plan.md): architecture, security, targets and costs
- [Decisions](docs/decisions.md): what we chose and what we rejected
- [Research](docs/research.md): job postings, competitors and technology
- [Hosting](docs/hosting.md): run it for other people

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems as described in [SECURITY.md](SECURITY.md).

## Licence

[Apache-2.0](LICENSE)
