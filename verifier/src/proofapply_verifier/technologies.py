"""Which import names prove which technology.

The name on PyPI often differs from the name in code (scikit-learn is imported as
sklearn), so every entry is written out. A technology that is not listed is an
error, never a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


class UnknownTechnologyError(LookupError):
    """We do not know how to check this technology yet."""


def _through_langchain(name: str) -> tuple[str, ...]:
    """LangChain's own classes for a vector store, which run the real one underneath."""
    return tuple(
        f"{package}.vectorstores.{item}"
        for package in ("langchain_community", "langchain")
        for item in (name, name.lower())
    )


@dataclass(frozen=True)
class Technology:
    name: str
    imports: tuple[str, ...]
    npm: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    # Tools that people run directly. Code without the import does not rule them out.
    runs_without_import: bool = False


_ALL = (
    Technology("Anthropic SDK", ("anthropic",), ("@anthropic-ai/sdk",), ("anthropic",)),
    Technology("Beautiful Soup", ("bs4",), (), ("beautifulsoup", "beautifulsoup4", "bs4")),
    Technology("Celery", ("celery",)),
    Technology(
        "ChromaDB",
        ("chromadb", "langchain_chroma", *_through_langchain("Chroma")),
        ("chromadb",),
        ("chroma",),
    ),
    Technology("CrewAI", ("crewai",)),
    Technology("Django", ("django",)),
    Technology("FAISS", ("faiss", *_through_langchain("FAISS"))),
    Technology("FastAPI", ("fastapi",)),
    Technology("Flask", ("flask",)),
    Technology("Hugging Face Transformers", ("transformers",), (), ("transformers",)),
    Technology("Keras", ("keras", "tensorflow.keras")),
    Technology(
        "LangChain",
        ("langchain", "langchain_core", "langchain_community", "langchain_openai"),
        ("langchain", "@langchain/core"),
    ),
    Technology("Langfuse", ("langfuse",), ("langfuse",)),
    Technology("LangGraph", ("langgraph",), ("@langchain/langgraph",)),
    Technology("LlamaIndex", ("llama_index",), ("llamaindex",)),
    Technology("Matplotlib", ("matplotlib",)),
    Technology("MLflow", ("mlflow",)),
    Technology("NumPy", ("numpy",)),
    Technology("OpenAI SDK", ("openai",), ("openai",), ("openai",)),
    Technology("OpenCV", ("cv2",), (), ("cv2",)),
    Technology("pandas", ("pandas",)),
    Technology(
        "Pinecone",
        ("pinecone", "langchain_pinecone", *_through_langchain("Pinecone")),
        ("@pinecone-database/pinecone",),
    ),
    Technology("Pydantic", ("pydantic",)),
    Technology("Pydantic AI", ("pydantic_ai",)),
    Technology("pytest", ("pytest",), runs_without_import=True),
    Technology("PyTorch", ("torch",), (), ("torch",)),
    Technology("Redis client", ("redis",), ("redis", "ioredis"), ("redis",)),
    Technology("scikit-learn", ("sklearn",), (), ("sklearn",)),
    Technology("spaCy", ("spacy",)),
    Technology("SQLAlchemy", ("sqlalchemy",)),
    Technology("Streamlit", ("streamlit",)),
    Technology("TensorFlow", ("tensorflow",)),
    Technology("XGBoost", ("xgboost",)),
)


def _key(name: str) -> str:
    return "".join(char for char in name.casefold() if char.isalnum())


_BY_NAME = {_key(name): tech for tech in _ALL for name in (tech.name, *tech.aliases)}


def find_technology(name: str) -> Technology:
    try:
        return _BY_NAME[_key(name)]
    except KeyError:
        raise UnknownTechnologyError(f"We cannot check {name!r} yet") from None


def technologies_in(text: str) -> tuple[str, ...]:
    """The technologies that a sentence names, such as "LangGraph" or "Redis".

    "OpenAI" alone means the service, which code can call without the SDK.
    """
    names_sdk = re.search(r"(?<!\w)SDKs?(?!\w)", text) is not None
    return tuple(
        name
        for name in known_technologies()
        if (names_sdk or not name.endswith(" SDK"))
        and re.search(
            rf"(?<!\w){re.escape(name.removesuffix(' SDK').removesuffix(' client'))}(?!\w)",
            text,
            re.IGNORECASE,
        )
    )


def known_technologies() -> tuple[str, ...]:
    return tuple(tech.name for tech in _ALL)
