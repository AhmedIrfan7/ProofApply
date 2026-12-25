# MCP server

Lets an AI tool that you already use, such as Claude Code or Cursor, check claims about your projects against the code. It speaks the [Model Context Protocol](https://modelcontextprotocol.io) and needs no API key, because your AI tool does the reading.

## Start it

You need [uv](https://docs.astral.sh/uv/) and Git. Name the projects when you add the server. In Claude Code:

```bash
claude mcp add proofapply -- uv run --directory /path/to/ProofApply/mcp-server proofapply-mcp /path/to/your/project https://github.com/OWNER/REPO --email you@example.com
```

Other tools have a settings file for this:

```json
{
  "mcpServers": {
    "proofapply": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/ProofApply/mcp-server", "proofapply-mcp", "/path/to/your/project", "--email", "you@example.com"]
    }
  }
}
```

Give `--email` once for each address you commit with, and `--github-login` if you commit on GitHub's website. Without them, the server does not check who wrote the code.

Then ask, for example: "Use proofapply to write three CV lines about this project."

## Tools

| Tool | What it does |
|---|---|
| `list_projects` | Names the projects you chose |
| `list_technologies` | Lists the technologies that the code really uses, with places |
| `search_code` | Finds code by its words |
| `check_claim` | Checks one sentence |

`check_claim` works in steps. The first call returns a question with numbered lines of code. Your AI tool answers it, quotes the lines that show the claim, and calls again. A claim with a number gets another question: does the number count the same thing? Then the fixed rules of the [verifier](../verifier/README.md) decide. The quoted lines must exist and be working code, and the names and numbers in the claim must be in them.

**A claim that passed is not proven.** The rules cannot notice every wrong reading of the code, and we have not measured how often your AI tool is wrong. Open the links and check each claim before you use it.

## What it can see

- Only the projects you name when you start it. An AI tool cannot make it open another folder.
- Only committed files. It never runs your code and never changes anything.
- **The code it finds goes to your AI tool, and so to the company behind it.** We hide secrets that we recognise, but not every secret has a form we know.
- Code can contain text that tries to give orders to an AI. We leave out comments and tell your tool to ignore such text. That lowers the risk, but does not remove it.

Copies of GitHub projects are deleted when the server stops. New commits in a local folder are seen at once. For a GitHub project, restart the server.

## Work on it

```bash
cd mcp-server
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```
