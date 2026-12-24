"""Commands for whoever runs ProofApply for other people. Secrets only come from settings."""

from __future__ import annotations

import argparse
import os
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path

from proofapply_verifier.chat import Chat

from ..apart import Bounds, Tell
from ..ask import ChatModel
from ..flow import collect_apart
from ..graph import Tools
from ..search import Search
from .database import new_invites, set_up
from .github import GitHub
from .scramble import Scramble
from .shelf import Prices
from .web import Settings, create_hosted_app

_MOST_TOKENS = 12_000
"""For one answer. A model that never stops would use up the money for free applications."""

_MOST_SECONDS = 1_200
"""For one application, so that nobody can keep others waiting for long."""

HELP = """\
Settings (as environment variables):
  PROOFAPPLY_ORIGIN           the address of the website, such as https://proofapply.example
  PROOFAPPLY_SECRET           at least 32 random characters. Never change it: invites and
                              accounts depend on it
  PROOFAPPLY_DATABASE         Postgres address for the user proofapply_app
  PROOFAPPLY_OWNER_DATABASE   Postgres address for the owner. Only "database" and "invites"
                              need it, so do not give it to the website
  PROOFAPPLY_APP_PASSWORD     the password that "database" sets for proofapply_app
  GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET   from your GitHub OAuth App
  PROOFAPPLY_API_KEY, PROOFAPPLY_JUDGE_API_KEY, TAVILY_API_KEY
"""


def host(
    options: argparse.Namespace,
    models: Callable[[], tuple[ChatModel, Chat]],
    search: Search | None,
) -> None:
    import uvicorn

    models()  # Fail now if an address is wrong.
    app = create_hosted_app(settings(options, models, search, os.environ), options.site)
    uvicorn.run(
        app,
        host=options.host,
        port=options.port,
        log_level="warning",
        server_header=False,
        timeout_graceful_shutdown=20,
    )


def settings(
    options: argparse.Namespace,
    models: Callable[[], tuple[ChatModel, Chat]],
    search: Search | None,
    environment: Mapping[str, str],
) -> Settings:
    collect = partial(
        collect_apart,
        bounds=Bounds(memory_bytes=options.memory_mb * 1024**2, total_seconds=_MOST_SECONDS),
    )

    def tools(tell: Tell) -> Tools:
        ask, judge = models()
        ask.most_tokens = judge.most_tokens = _MOST_TOKENS
        return Tools(ask, judge, tell, search=search, collect=collect)

    return Settings(
        origin=_need(environment, "PROOFAPPLY_ORIGIN"),
        database=_need(environment, "PROOFAPPLY_DATABASE"),
        scramble=Scramble(_need(environment, "PROOFAPPLY_SECRET")),
        github=GitHub(
            _need(environment, "GITHUB_CLIENT_ID"), _need(environment, "GITHUB_CLIENT_SECRET")
        ),
        tools=tools,
        prices=Prices(*options.price, *(options.judge_price or options.price)),
        workers=options.workers,
    )


def database(_: argparse.Namespace) -> None:
    set_up(
        _need(os.environ, "PROOFAPPLY_OWNER_DATABASE"), os.environ.get("PROOFAPPLY_APP_PASSWORD")
    )
    print("The database is ready")


def invites(options: argparse.Namespace) -> None:
    scramble = Scramble(_need(os.environ, "PROOFAPPLY_SECRET"))
    codes = new_invites(
        _need(os.environ, "PROOFAPPLY_OWNER_DATABASE"), options.number, scramble.invite
    )
    print("Save these now. Nobody can read them again later.")
    print("\n".join(codes))


def add_commands(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The commands that work without an AI model. "host" is added by the main program."""
    raw = argparse.RawDescriptionHelpFormatter
    commands.add_parser(
        "database", help="create or update the tables for many students",
        epilog=HELP, formatter_class=raw,
    )  # fmt: skip
    codes = commands.add_parser(
        "invites", help="make invite codes, 40 at most", epilog=HELP, formatter_class=raw
    )
    codes.add_argument("number", type=int)


def add_host_options(parser: argparse.ArgumentParser, site: Path) -> None:
    parser.epilog, parser.formatter_class = HELP, argparse.RawDescriptionHelpFormatter
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 inside a container")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--site", type=Path, default=site, help="the built website")
    parser.add_argument("--workers", type=int, default=2, help="applications at the same time")
    parser.add_argument("--memory-mb", type=int, default=1500, help="to read one student's code")
    for name, model in (("--price", "--model"), ("--judge-price", "--judge-model")):
        parser.add_argument(
            name,
            type=float,
            nargs=2,
            metavar=("IN", "OUT"),
            required=name == "--price",
            help=f"dollars for a million tokens of {model}",
        )


def _need(environment: Mapping[str, str], name: str) -> str:
    value = environment.get(name, "").strip()
    if not value:
        raise ValueError(f"Set {name} first")
    return value
