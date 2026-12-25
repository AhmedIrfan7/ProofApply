"""The ``proofapply`` command: draft, review, export."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from importlib.util import find_spec
from pathlib import Path

from proofapply_verifier import GitError
from proofapply_verifier.chat import LOCAL, Chat, ChatError
from proofapply_verifier.verify import ANSWER_SCHEMA

from .apart import Tell
from .application import Application, NotApprovedError
from .ask import ChatModel
from .export import export
from .flow import open_projects, prepare
from .ledger import Claim, passages
from .local import NotReadyError, ready_model, ready_site
from .profile import load_profile
from .questions import ask_about
from .search import Search, Tavily

_STATE = "application.json"
_WEB = Path(__file__).resolve().parents[3] / "web"
_SITE = _WEB / "out"
_MODEL = "gemma4:e4b"
_KEYS = (
    "For a paid service, put its key in PROOFAPPLY_API_KEY, and the judge's key in"
    " PROOFAPPLY_JUDGE_API_KEY. Parts of your code are then sent to that service."
    " With a key from tavily.com in TAVILY_API_KEY, it also reads about the company on the web."
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="proofapply",
        description="Draft a job application in which every technical claim is checked in code.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    draft = commands.add_parser(
        "draft",
        help="read a job post and your code, and prepare a draft",
        epilog=_KEYS,
    )
    draft.add_argument("--job", type=Path, required=True, help="a text file with the job post")
    draft.add_argument("--profile", type=Path, required=True, help="a TOML file about you")
    draft.add_argument("--repo", action="append", required=True, help="a public GitHub address")
    _add_models(draft)
    draft.add_argument("--out", type=Path, required=True, help="a folder for the results")

    review = commands.add_parser("review", help="approve or reject each claim")
    review.add_argument("folder", type=Path)
    finish = commands.add_parser("export", help="write the CV, texts and evidence report")
    finish.add_argument("folder", type=Path)

    serve = commands.add_parser("serve", help="run the website on this computer", epilog=_KEYS)
    _add_models(serve)
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument(
        "--data", type=Path, default=Path("proofapply.db"), help="where your work is saved"
    )
    serve.add_argument("--site", type=Path, default=_SITE, help="the built website")
    _add_hosted(commands)
    return parser


def _add_hosted(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Only if the parts for many students are installed. One computer does not need them."""
    if find_spec("psycopg") is None:
        return
    from .hosted.cli import add_commands, add_host_options

    host = commands.add_parser("host", help="run the website for many students")
    _add_models(host)
    add_host_options(host, _SITE)
    add_commands(commands)


def _add_models(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", help=f"default: {_MODEL} in Ollama on this computer")
    parser.add_argument("--url", default=LOCAL, help="default: Ollama on this computer")
    parser.add_argument("--judge-model", help="another model that checks the claims")
    parser.add_argument("--judge-url", help="where the judge runs")


def main(arguments: Sequence[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    try:
        _run(options)
    except (ChatError, GitError, NotApprovedError, OSError, ValueError) as error:
        print(f"Error: {_printable(str(error))}", file=sys.stderr)
        return 2
    return 0


def _run(options: argparse.Namespace) -> None:
    ours = {"draft": _draft, "review": _review, "export": _export, "serve": _serve}
    if options.command in ours:
        ours[options.command](options)
        return
    from .hosted import cli as hosted

    if options.command == "host":
        _check_site(options.site)
        hosted.host(options, lambda: _models(options, must_be_ready=False), _search())
    else:
        {"database": hosted.database, "invites": hosted.invites}[options.command](options)


def _draft(options: argparse.Namespace) -> None:
    profile = load_profile(options.profile)
    post = options.job.read_text(encoding="utf-8")
    ask, judge = _models(options)
    print("Copying the projects", flush=True)
    with open_projects(options.repo) as projects:
        application = prepare(
            post,
            profile,
            projects,
            ask,
            judge,
            tell=lambda text: print(text, flush=True),
            search=_search(),
        )
    options.out.mkdir(parents=True, exist_ok=True)
    application.save(options.out / _STATE)
    for name in application.left_out:
        print(f"Left out, because no commit in it is yours: {name}")
    _print_company(application)
    _print_gaps(application)
    print(
        f"Tokens: {ask.tokens_in + judge.tokens_in} in, {ask.tokens_out + judge.tokens_out} out\n"
        f"Claims to review: {len(application.undecided)}\n"
        f"Next: proofapply review {options.out}"
    )


def _models(options: argparse.Namespace, *, must_be_ready: bool = True) -> tuple[ChatModel, Chat]:
    key = os.environ.get("PROOFAPPLY_API_KEY")
    model, judge_url = options.model, options.judge_url or options.url
    if model is None:
        if options.url != LOCAL:
            raise ValueError("Say which model of this service to use, with --model")
        model = _MODEL
    # Never send one service's key to another service.
    judge_key = os.environ.get("PROOFAPPLY_JUDGE_API_KEY") or (
        key if judge_url == options.url else None
    )

    def ready(name: str, url: str) -> str:
        try:
            return ready_model(name, url)
        except NotReadyError:
            if must_be_ready:
                raise
            return name  # Some steps need no model. The others will say what is wrong.

    return (
        ChatModel(ready(model, options.url), options.url, key),
        Chat(ready(options.judge_model or model, judge_url), ANSWER_SCHEMA, judge_url, judge_key),
    )


def _search() -> Search | None:
    key = os.environ.get("TAVILY_API_KEY")
    return Tavily(key) if key else None


def _serve(options: argparse.Namespace) -> None:
    # Loaded here, so that the other commands start quickly.
    import uvicorn

    from .graph import Tools
    from .web import create_app

    if options.site == _SITE:
        ready_site(_WEB, lambda text: print(text, flush=True))
    _check_site(options.site)
    try:
        _models(options)  # Fail now if an address is wrong.
    except NotReadyError as error:  # Older applications can be read without a model.
        print(f"Before you start an application: {_printable(str(error))}")

    def tools(tell: Tell) -> Tools:
        return Tools(*_models(options, must_be_ready=False), tell, search=_search())

    app = create_app(options.data, tools, options.site)
    print(f"Open http://127.0.0.1:{options.port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")


def _check_site(site: Path) -> None:
    if not (site / "index.html").is_file():
        raise ValueError(f"No website in {site}. Build it first: see web/README.md")


def _review(options: argparse.Namespace) -> None:
    path = options.folder / _STATE
    application = Application.load(path)
    questions = ask_about(
        [*map(application.claim, application.draft.claim_ids), *application.spare]
    )

    def show(claim: Claim) -> None:
        print(f"\n{claim.id}  {_printable(claim.project)}\n  {_printable(claim.text)}")
        print(f"  Result: {claim.verdict} ({_printable(claim.reason)})")
        if claim.part:
            print(f"  You {claim.part}")
        for passage in passages(claim.evidence):
            print(f"    {_printable(passage.link or passage.where)}")
            for line in passage.text.splitlines():
                print(f"      {_printable(line)}")
        print("  An interviewer could ask:")
        for question in questions[claim.id]:
            print(f"    {_printable(question)}")

    for claim in application.undecided:
        show(claim)
        yes = _says_yes("Is this true, and can you explain it in an interview?")
        application = (application.approve if yes else application.reject)(claim.id)
        application.save(path)
    if (spare := application.spare) and _says_yes(
        f"\n{len(spare)} more claims passed the check. Do you want to see them?"
    ):
        for claim in spare:
            show(claim)
            if _says_yes("Do you want to add it?"):
                application = application.add(claim.id)
                application.save(path)
    if application.waiting_opening:
        print("\nAn AI model wrote this sentence for the start of your email:")
        print(f"  {_printable(application.waiting_opening)}")
        keep = _says_yes("Do you mean it too?")
        application = application.approve_opening() if keep else application.without_opening()
        application.save(path)
    _print_gaps(application)
    print(f"Everything is decided. Next: proofapply export {options.folder}")


def _says_yes(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def _export(options: argparse.Namespace) -> None:
    application = Application.load(options.folder / _STATE)
    for name, content in export(application).items():
        (options.folder / name).write_bytes(content)
        print(f"Wrote {options.folder / name}")


def _print_company(application: Application) -> None:
    company = application.company
    if company.facts:
        print(f"\nAbout {_printable(application.job.company)}:")
        for fact in company.facts:
            print(f"  - {_printable(fact.text)} ({_printable(fact.link or fact.source)})")
    if company.note:
        print(f"\n{_printable(company.note)}")


def _print_gaps(application: Application) -> None:
    if application.gaps:
        print("\nThe job also asks for these, but your application does not show them:")
        for need in application.gaps:
            print(f"  - {_printable(need.summary)}")
        print()


def _printable(text: str) -> str:
    """Code and job posts come from strangers, so do not let them control the terminal."""
    return text if text.isprintable() else text.encode("unicode_escape").decode("ascii")


if __name__ == "__main__":
    raise SystemExit(main())
