"""What proves which technology: an imported name, or lines in certain files.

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
class Sign:
    """Lines that prove a language or a tool that code does not import, such as Docker."""

    path: re.Pattern[str]
    """A pattern for the path of the file, in small letters."""
    line: re.Pattern[str]
    """A pattern for a line of it, without comments."""
    least: int = 1
    """How many lines of one file have to match."""


def _sign(path: str, line: str, least: int = 1) -> Sign:
    return Sign(re.compile(path), re.compile(line), least)


@dataclass(frozen=True)
class Technology:
    name: str
    imports: tuple[str, ...] = ()
    npm: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    signs: tuple[Sign, ...] = ()
    # Tools that people run directly. Code without the import does not rule them out.
    runs_without_import: bool = False
    # Whether a claim that names it is wrong if the package is not used. Not for tools that
    # often work behind another one, and not for names that are also ordinary words.
    decides_claims: bool = False
    is_language: bool = False


def _language(name: str, endings: str, *aliases: str, least: int = 15) -> Technology:
    """A language counts if a file has enough lines of real code in it."""
    # Settings files are often written by a tool.
    path = rf"^(?!.*(\.config\.|\.d\.ts$|\.min\.)).*\.({endings})$"
    return Technology(name, aliases=aliases, signs=(_sign(path, r"\w", least),), is_language=True)


def _library(
    name: str, imports: str = "", npm: str = "", *aliases: str, signs: tuple[Sign, ...] = ()
) -> Technology:
    return Technology(name, tuple(imports.split()), tuple(npm.split()), aliases, signs)


def _marked(name: str, path: str, line: str, *aliases: str, least: int = 1) -> Technology:
    """A tool that shows in the lines of certain files, and not in an import."""
    return Technology(name, aliases=aliases, signs=(_sign(path, line, least),))


def _database(
    jdbc: str, prisma: str = "", address: str = "", *, go: str = "", rust: str = "", net: str = ""
) -> tuple[Sign, ...]:
    """Settings and calls that say which database is used. The code often names no driver."""
    signs = [
        _sign(_JAVA_SETTINGS, rf"^\s*[\w.-]+\s*[=:].*\bjdbc:{jdbc}:"),
        _sign(_JVM, rf"\"jdbc:{jdbc}:"),
    ]
    if prisma:
        signs.append(_sign(r"\.prisma$", rf"^\s*provider\s*=\s*\"{prisma}\""))
    if address:
        # Something has to follow, so that a test for the start of an address does not count.
        signs.append(_sign(r"\.py$", rf"[\"']{address}(\+\w+)?://[\w{{%/]"))
    if go:
        signs.append(_sign(r"\.go$", rf"\bsql\.Open\(\s*\"{go}\""))
    if rust:
        signs.append(_sign(r"\.rs$", rf"^(?!\s*(pub\s+)?use\b).*\b({rust})\b"))
    if net:
        signs.append(_sign(r"\.cs$", rf"\.Use{net}\("))
    return tuple(signs)


def _deciding(name: str, *more: tuple[str, ...], runs_without_import: bool = False) -> Technology:
    imports, npm, aliases = (*more, (), (), ())[:3]
    return Technology(name, imports, npm, aliases, (), runs_without_import, decides_claims=True)


_JVM = r"\.(java|kt)$"
_SCRIPT = r"\.(js|jsx|mjs|cjs|ts|tsx)$"
_JAVA_SETTINGS = r"(^|/)(application|bootstrap)(-[\w-]+)?\.ya?ml$|\.properties(\.example)?$"
_NODE = "fs path http https crypto os child_process stream events url util worker_threads"

# The most telling ones first, because a CV has room for only a few.
_ALL = (
    _language("Python", "py|ipynb", "python3"),
    _language("TypeScript", "ts|tsx", "ts"),
    _language("JavaScript", "js|jsx|mjs|cjs", "js", "es6"),
    _language("Java", "java"),
    _language("Kotlin", "kt|kts"),
    Technology(
        "C++",
        aliases=("cpp",),
        signs=(
            _sign(r"\.(cpp|cc|cxx|hpp)$", r"\w", 15),
            # C uses the same ending for its headers.
            _sign(r"\.h$", r"^\s*(class\s|namespace\b|using\s|public\s*:|private\s*:)|\bstd::", 5),
        ),
    ),
    _language("C", "c"),
    _language("C#", "cs", "csharp"),
    _language("Rust", "rs"),
    _language("Go", "go", "golang"),
    _language("Swift", "swift"),
    _language("Dart", "dart"),
    _language("PHP", "php"),
    _language("Ruby", "rb"),
    _language("Scala", "scala"),
    _language("Solidity", "sol"),
    _language("R", "r"),
    _deciding("LangGraph", ("langgraph",), ("@langchain/langgraph",)),
    _deciding(
        "LangChain",
        ("langchain", "langchain_core", "langchain_community", "langchain_openai"),
        ("langchain", "@langchain/core"),
    ),
    _deciding("LlamaIndex", ("llama_index",), ("llamaindex",)),
    _deciding("CrewAI", ("crewai",)),
    _library("AutoGen", "autogen autogen_agentchat autogen_core"),
    _deciding("Pydantic AI", ("pydantic_ai",)),
    _library("Google ADK", "google.adk"),
    _library("Semantic Kernel", "semantic_kernel"),
    _library("smolagents", "smolagents"),
    _library("Agno", "agno"),
    _library("DSPy", "dspy"),
    _library("Haystack", "haystack"),
    _library("Model Context Protocol", "mcp fastmcp", "@modelcontextprotocol/sdk", "mcp"),
    _deciding("OpenAI SDK", ("openai",), ("openai",), ("openai",)),
    _deciding("Anthropic SDK", ("anthropic",), ("@anthropic-ai/sdk",), ("anthropic",)),
    _library(
        "Gemini SDK",
        "google.generativeai google.genai langchain_google_genai",
        "@google/generative-ai @google/genai",
        "gemini",
        "google gemini",
    ),
    _library("Groq", "groq langchain_groq", "groq-sdk"),
    _library("Mistral SDK", "mistralai langchain_mistralai", "@mistralai/mistralai", "mistral"),
    _library("Cohere", "cohere langchain_cohere", "cohere-ai"),
    _library("Vercel AI SDK", "", "ai @ai-sdk", "ai sdk"),
    _library(
        "Azure OpenAI",
        "openai.AzureOpenAI openai.AsyncAzureOpenAI langchain_openai.AzureChatOpenAI "
        "langchain_openai.AzureOpenAIEmbeddings",
    ),
    _library(
        "Vertex AI",
        "vertexai google.cloud.aiplatform langchain_google_vertexai",
        "@google-cloud/vertexai",
    ),
    _library(
        "Amazon Bedrock",
        "langchain_aws",
        "@aws-sdk/client-bedrock-runtime @ai-sdk/amazon-bedrock",
        "bedrock",
        "aws bedrock",
        signs=(_sign(r"\.py$", r"\bclient\(.*[\"']bedrock(-[\w-]+)?[\"']"),),
    ),
    _library("Ollama", "ollama langchain_ollama", "ollama"),
    _library("vLLM", "vllm"),
    _library("llama.cpp", "llama_cpp", "node-llama-cpp", "llama-cpp-python"),
    _library("Instructor", "instructor"),
    _library("Tavily", "tavily langchain_tavily", "@tavily/core"),
    _library("LiveKit", "livekit", "livekit-client livekit-server-sdk @livekit/components-react"),
    _library("ElevenLabs", "elevenlabs", "elevenlabs @elevenlabs/elevenlabs-js"),
    _library("LiteLLM", "litellm"),
    _deciding("Hugging Face Transformers", ("transformers",), (), ("transformers", "hugging face")),
    _library("Sentence Transformers", "sentence_transformers"),
    _library("PEFT", "peft", "", "lora", "qlora"),
    _library("TRL", "trl"),
    _library("Unsloth", "unsloth"),
    _library("Diffusers", "diffusers"),
    _library("Whisper", "whisper faster_whisper"),
    _deciding("PyTorch", ("torch",), (), ("torch",)),
    _deciding("TensorFlow", ("tensorflow",)),
    _deciding("Keras", ("keras", "tensorflow.keras")),
    _deciding("scikit-learn", ("sklearn",), (), ("sklearn",)),
    _deciding("XGBoost", ("xgboost",)),
    _library("LightGBM", "lightgbm"),
    _deciding("spaCy", ("spacy",)),
    _library("NLTK", "nltk"),
    _deciding("OpenCV", ("cv2",), (), ("cv2",)),
    _library("Ultralytics YOLO", "ultralytics", "", "yolo", "ultralytics", "yolov8"),
    _library("MediaPipe", "mediapipe"),
    _library("Tesseract OCR", "pytesseract", "tesseract.js", "tesseract"),
    _library("ONNX", "onnx onnxruntime", "onnxruntime-web onnxruntime-node"),
    _library("JAX", "jax"),
    _library("Ragas", "ragas"),
    _library("DeepEval", "deepeval"),
    _library("Weights & Biases", "wandb", "", "wandb"),
    _deciding("MLflow", ("mlflow",)),
    _deciding("Langfuse", ("langfuse",), ("langfuse",)),
    _library("LangSmith", "langsmith", "langsmith"),
    _deciding("FAISS", ("faiss", *_through_langchain("FAISS"))),
    _deciding(
        "ChromaDB",
        ("chromadb", "langchain_chroma", *_through_langchain("Chroma")),
        ("chromadb",),
        ("chroma",),
    ),
    _library("Qdrant", "qdrant_client langchain_qdrant", "@qdrant/js-client-rest"),
    _deciding(
        "Pinecone",
        ("pinecone", "langchain_pinecone", *_through_langchain("Pinecone")),
        ("@pinecone-database/pinecone",),
    ),
    _library("Weaviate", "weaviate langchain_weaviate", "weaviate-client"),
    _library("Milvus", "pymilvus langchain_milvus", "@zilliz/milvus2-sdk-node"),
    _library(
        "pgvector",
        "pgvector langchain_postgres",
        "pgvector",
        signs=(_sign(r"\.sql$", r"(?i)\bvector\s*\(\s*\d+\s*\)"),),
    ),
    _deciding("FastAPI", ("fastapi",)),
    _deciding("Flask", ("flask",)),
    _deciding("Django", ("django",)),
    _library("Django REST framework", "rest_framework", "", "drf"),
    _library("React", "", "react react-dom", "reactjs", "react.js"),
    _library("Next.js", "", "next", "next", "nextjs"),
    _library(
        "Node.js",
        "",
        f"express fastify koa {_NODE} " + " ".join(f"node:{name}" for name in _NODE.split()),
        "node",
        "nodejs",
    ),
    _library("Express", "", "express", "express.js", "expressjs"),
    _library("NestJS", "", "@nestjs/common", "nest.js"),
    _library("Hono", "", "hono"),
    _library("tRPC", "", "@trpc/server @trpc/client @trpc/react-query"),
    _library("Vue", "", "vue", "vue.js"),
    _library("Angular", "", "@angular/core", "angularjs"),
    _library("Svelte", "", "svelte @sveltejs/kit"),
    _library("React Native", "", "react-native"),
    _library("Expo", "", "expo expo-router expo-status-bar"),
    _library(
        "Tailwind CSS",
        "",
        "tailwindcss",
        "tailwind",
        signs=(
            _sign(r"\.(css|scss)$", r"@tailwind\b|@import\s+[\"']tailwindcss|@theme\b"),
            _sign(r"(^|/)tailwind\.config\.\w+$", r"\bcontent\s*:"),
        ),
    ),
    Technology(
        "Spring Boot",
        aliases=("spring",),
        signs=(
            _sign(
                _JVM,
                r"@(SpringBootApplication|RestController|GetMapping|PostMapping|Autowired)\b",
                2,
            ),
        ),
    ),
    _marked(
        "Spring Security",
        _JVM,
        r"@Enable(\w*)Security\b|\bSecurityFilterChain\b|\bextends\s+WebSecurityConfigurerAdapter\b",
    ),
    _marked(
        "Spring Data JPA",
        _JVM,
        r"(\bextends|:)\s*(Jpa|Crud|PagingAndSorting|ListCrud)Repository\s*<",
        "jpa",
    ),
    Technology(
        "Android SDK",
        aliases=("android",),
        signs=(
            _sign(
                _JVM,
                r"(:\s*|extends\s+)(Component|AppCompat|Fragment)?(Activity|Fragment|ViewModel)\b",
            ),
        ),
    ),
    Technology("Jetpack Compose", signs=(_sign(r"\.kt$", r"@Composable\b", 2),)),
    Technology(
        "Flutter",
        signs=(_sign(r"\.dart$", r"extends\s+(StatelessWidget|StatefulWidget|State<)"),),
    ),
    Technology(
        "JavaFX",
        signs=(_sign(r"\.java$", r"\bFXMLLoader\b|\bvoid\s+start\s*\((final\s+)?Stage\s"),),
    ),
    Technology(
        "Retrofit", signs=(_sign(_JVM, r"\bRetrofit\.Builder\(|@(GET|POST|PUT|DELETE)\(", 2),)
    ),
    _marked(
        "Volley", _JVM, r"\bVolley\.newRequestQueue\(|\b(String|JsonObject|JsonArray)Request\("
    ),
    Technology("Room", signs=(_sign(_JVM, r"@Dao\b|@Database\s*\("),)),
    _marked("Hilt", _JVM, r"@(HiltAndroidApp|AndroidEntryPoint|HiltViewModel)\b", "dagger hilt"),
    _marked(
        "Kotlin Coroutines",
        r"\.kt$",
        r"\bsuspend\s+fun\b|\b(viewModelScope|lifecycleScope)\.launch\b",
        "coroutines",
        least=2,
    ),
    Technology("JUnit", signs=(_sign(_JVM, r"^\s*@Test\b", 2),)),
    _marked("Mockito", _JVM, r"@(Mock|InjectMocks|MockBean)\b|\bMockito\.\w+\("),
    Technology("SwiftUI", signs=(_sign(r"\.swift$", r":\s*View\s*\{"),)),
    Technology("Laravel", signs=(_sign(r"\.php$", r"^\s*use\s+Illuminate\\", 2),)),
    Technology("Gin", signs=(_sign(r"\.go$", r"\bgin\.(Default|New|Context)\b", 2),)),
    Technology("Tokio", signs=(_sign(r"\.rs$", r"\btokio::", 2),)),
    Technology("Axum", signs=(_sign(r"\.rs$", r"\baxum::", 2),)),
    Technology("OpenGL", signs=(_sign(r"\.(c|cc|cpp|h|hpp)$", r"\bgl[A-Z]\w+\s*\(", 5),)),
    Technology("Unity", signs=(_sign(r"\.cs$", r":\s*MonoBehaviour\b"),)),
    Technology(
        "ASP.NET",
        aliases=("asp.net core", ".net"),
        signs=(_sign(r"\.cs$", r"\[ApiController\]|\bWebApplication\.CreateBuilder\b"),),
    ),
    # Many students write "using namespace sf", so the prefix may be missing.
    _marked("SFML", r"\.(cpp|cc|h|hpp)$", r"\bsf::[A-Z]\w+|\bRenderWindow\b", least=3),
    _library(
        "Tauri", "", "@tauri-apps/api", signs=(_sign(r"\.rs$", r"\btauri::(Builder|command)\b"),)
    ),
    _library("Electron", "", "electron"),
    _library(
        "PostgreSQL",
        "psycopg psycopg2 asyncpg",
        "pg postgres @vercel/postgres @neondatabase/serverless",
        "postgres",
        signs=_database(
            "postgresql",
            "postgresql",
            "postgres(ql)?",
            go="(postgres|pgx)",
            rust="PgPool|PgConnection|tokio_postgres::\\w+",
            net="Npgsql",
        ),
    ),
    _library(
        "MySQL",
        "pymysql MySQLdb mysql.connector aiomysql",
        "mysql mysql2",
        signs=(
            *_database("mysql", "mysql", "mysql", go="mysql", rust="MySqlPool", net="MySql"),
            _sign(r"\.php$", r"\bnew\s+mysqli\(|\bmysqli_connect\(|\bPDO\(\s*[\"']mysql:"),
        ),
    ),
    _library(
        "SQLite",
        "sqlite3 aiosqlite",
        "sqlite3 better-sqlite3",
        signs=(
            *_database(
                "sqlite",
                "sqlite",
                "sqlite",
                go="sqlite3?",
                rust="SqlitePool|rusqlite::\\w+",
                net="Sqlite",
            ),
            _sign(_JVM, r"^(?!\s*import\b).*\bSQLite(OpenHelper|Database)\b"),
            _sign(r"\.(c|cc|cpp|h|hpp|swift)$", r"\bsqlite3_open(_v2)?\("),
        ),
    ),
    _library(
        "Oracle Database",
        "oracledb cx_Oracle",
        "oracledb",
        "oracle",
        signs=_database("oracle", "", "oracle"),
    ),
    _library(
        "SQL Server",
        "pymssql",
        "mssql tedious",
        "mssql",
        "microsoft sql server",
        signs=_database("sqlserver", "sqlserver", "mssql", net="SqlServer"),
    ),
    _library(
        "MongoDB",
        "pymongo motor mongoengine beanie",
        "mongodb mongoose",
        "mongo",
        "mongoose",
        signs=(
            _sign(r"\.prisma$", r"^\s*provider\s*=\s*\"mongodb\""),
            _sign(_JVM, r"(\bextends|:)\s*MongoRepository\s*<|\bMongoTemplate\b"),
        ),
    ),
    _library(
        "Elasticsearch", "elasticsearch", "@elastic/elasticsearch", "elastic", "elastic search"
    ),
    _library("DuckDB", "duckdb", "duckdb"),
    _library("Neo4j", "neo4j langchain_neo4j", "neo4j-driver"),
    _library("Supabase", "supabase", "@supabase/supabase-js @supabase/ssr"),
    _library(
        "Firebase",
        "firebase_admin",
        "firebase firebase-admin",
        signs=(
            _sign(
                r"\.(java|kt|dart|swift)$",
                r"^(?!\s*import\b).*\bFirebase(App|Auth|Database|Firestore|Messaging|Storage)",
                2,
            ),
            _sign(
                r"\.(java|kt|dart|swift)$",
                r"\bFirebase(Auth|Database|Firestore|Messaging|Storage)\.(getInstance\(|instance\b)"
                r"|(:|\bextends)\s*FirebaseMessagingService\b",
            ),
        ),
    ),
    Technology(
        "SQL",
        is_language=True,
        signs=(
            _sign(
                r"\.sql$",
                r"(?i)^\s*(select|insert\s+into|update|delete\s+from|create\s+(table|view|index))\b",
                3,
            ),
        ),
    ),
    _deciding("SQLAlchemy", ("sqlalchemy", "flask_sqlalchemy")),
    _library("SQLModel", "sqlmodel"),
    _library("Alembic", "alembic"),
    _library("Prisma", "", "@prisma/client"),
    _library("Sequelize", "", "sequelize"),
    _library("TypeORM", "", "typeorm @nestjs/typeorm"),
    _library("Drizzle ORM", "", "drizzle-orm", "drizzle"),
    _deciding("Redis client", ("redis",), ("redis", "ioredis"), ("redis",)),
    _deciding("Celery", ("celery",)),
    _library(
        "Kafka",
        "kafka confluent_kafka aiokafka",
        "kafkajs",
        "apache kafka",
        signs=(_sign(_JVM, r"@KafkaListener\b|\bKafkaTemplate\b"),),
    ),
    _library(
        "RabbitMQ",
        "pika aio_pika",
        "amqplib",
        signs=(_sign(_JVM, r"@RabbitListener\b|\bRabbitTemplate\b"),),
    ),
    _library("gRPC", "grpc", "@grpc/grpc-js", signs=(_sign(r"\.proto$", r"^\s*rpc\s+\w+"),)),
    Technology(
        "Docker",
        aliases=("dockerfile", "containers"),
        signs=(
            _sign(
                r"(^|/)(dockerfile(\.[\w-]+)?|[\w-]+\.dockerfile)$",
                r"^\s*(FROM|RUN|COPY|ADD|CMD|ENTRYPOINT)\b",
                3,
            ),
        ),
    ),
    Technology(
        "Docker Compose",
        signs=(
            _sign(
                r"(^|/)(docker-)?compose([.-][\w-]+)*\.ya?ml$",
                r"^\s*(services|image|build|ports|volumes|environment|depends_on)\s*:",
                3,
            ),
        ),
    ),
    Technology(
        "Kubernetes",
        aliases=("k8s",),
        signs=(
            _sign(
                r"\.ya?ml$",
                r"^kind:\s*(Deployment|Service|StatefulSet|Ingress|CronJob|DaemonSet|Pod)\s*$",
            ),
        ),
    ),
    Technology(
        "Terraform",
        signs=(_sign(r"\.tf$", r"^\s*(resource|module|provider|data)\s+\"", 2),),
    ),
    Technology(
        "GitHub Actions",
        signs=(
            _sign(
                r"^\.github/workflows/[^/]+\.ya?ml$",
                r"^\s*(-\s*)?(jobs|runs-on|steps|uses|run)\s*:",
                4,
            ),
        ),
    ),
    _marked(
        "GitLab CI", r"(^|/)\.gitlab-ci\.yml$", r"^\s*(stages|script|image|stage)\s*:", least=3
    ),
    _marked("Jenkins", r"(^|/)jenkinsfile$", r"^\s*(pipeline|agent|stages|stage|steps)\b", least=3),
    _marked(
        "Nginx",
        r"(^|/)(nginx[\w.-]*\.conf|nginx/.*\.conf)$",
        r"^\s*(server|listen|location|proxy_pass|root|upstream)\b",
        least=3,
    ),
    _library("AWS SDK", "boto3 aiobotocore", "aws-sdk @aws-sdk", "aws", "boto3"),
    _library("Azure SDK", "azure", "@azure", "azure"),
    _library("Google Cloud SDK", "google.cloud", "@google-cloud", "google cloud", "gcp"),
    _library("OpenTelemetry", "opentelemetry", "@opentelemetry"),
    _library("Prometheus", "prometheus_client", "prom-client"),
    _library("Sentry", "sentry_sdk", "@sentry"),
    Technology(
        "n8n",
        signs=(_sign(r"\.json$", r"\"type\"\s*:\s*\"(n8n-nodes-base|@n8n/[\w-]+)\.", 3),),
    ),
    _deciding("Pydantic", ("pydantic",)),
    _deciding("pandas", ("pandas",)),
    _deciding("NumPy", ("numpy",)),
    _library("Polars", "polars"),
    _library("SciPy", "scipy"),
    _library("PySpark", "pyspark", "", "spark", "apache spark"),
    _library("Airflow", "airflow", "", "apache airflow"),
    _deciding("Matplotlib", ("matplotlib",)),
    _library("Seaborn", "seaborn"),
    _library("Plotly", "plotly", "plotly.js"),
    _deciding("Streamlit", ("streamlit",)),
    _library("Gradio", "gradio"),
    _library("Chainlit", "chainlit"),
    _library("Socket.IO", "socketio flask_socketio", "socket.io socket.io-client", "socketio"),
    _library(
        "WebSockets",
        "websockets fastapi.WebSocket starlette.websockets flask_sock",
        "ws",
        "websocket",
        signs=(_sign(_SCRIPT, r"\bnew\s+WebSocket\("),),
    ),
    _library(
        "WebRTC",
        "aiortc",
        "simple-peer peerjs",
        signs=(_sign(_SCRIPT, r"\bnew\s+(window\.)?RTCPeerConnection\("),),
    ),
    _library("GraphQL", "graphql strawberry graphene", "graphql @apollo/client @apollo/server"),
    _library("Redux", "", "@reduxjs/toolkit redux react-redux"),
    _library("Zustand", "", "zustand"),
    _library("TanStack Query", "", "@tanstack/react-query", "react query"),
    _library("Material UI", "", "@mui/material @material-ui/core", "mui"),
    _library(
        "Bootstrap",
        "",
        "bootstrap react-bootstrap",
        signs=(
            _sign(r"\.(html|ejs|php|jsp)$", r"<(link|script)\b.*\bbootstrap[\w@/.-]*\.(css|js)\b"),
        ),
    ),
    _library(
        "jQuery",
        "",
        "jquery",
        signs=(_sign(r"\.(html|ejs|php|jsp)$", r"<script\b.*\bjquery[\w@/.-]*\.js\b"),),
    ),
    _library("Framer Motion", "", "framer-motion motion/react"),
    _library("Zod", "", "zod"),
    _library("Three.js", "", "three @react-three/fiber"),
    _library("D3", "", "d3", "d3.js"),
    _library("Chart.js", "", "chart.js react-chartjs-2"),
    _library("Recharts", "", "recharts"),
    _library("Leaflet", "", "leaflet react-leaflet"),
    _library("Stripe", "stripe", "stripe @stripe/stripe-js"),
    _library("Selenium", "selenium", "selenium-webdriver"),
    _library("Playwright", "playwright", "playwright @playwright/test"),
    _library("Puppeteer", "", "puppeteer puppeteer-core"),
    _library("Scrapy", "scrapy"),
    _deciding("Beautiful Soup", ("bs4",), (), ("beautifulsoup", "beautifulsoup4", "bs4")),
    _library("JSON Web Tokens", "jwt jose", "jsonwebtoken jose", "jwt"),
    _library("bcrypt", "bcrypt", "bcrypt bcryptjs bcrypt-ts"),
    _library("Auth.js", "", "next-auth @auth/core", "nextauth", "nextauth.js"),
    _library("Clerk", "", "@clerk/nextjs @clerk/clerk-react"),
    _library("Passport.js", "", "passport", "passport"),
    _library("Twilio", "twilio", "twilio"),
    _library("Cloudinary", "cloudinary", "cloudinary"),
    _library("ethers.js", "", "ethers", "ethers"),
    _library("Pygame", "pygame"),
    _library("Tkinter", "tkinter customtkinter"),
    _library("PyQt", "PyQt5 PyQt6 PySide6"),
    _marked("OpenMP", r"\.(c|cc|cpp|h|hpp)$", r"^\s*#pragma\s+omp\b"),
    _library(
        "MPI",
        "mpi4py",
        signs=(_sign(r"\.(c|cc|cpp)$", r"\bMPI_(Init|Send|Recv|Bcast|Reduce)\w*\("),),
    ),
    _marked("CUDA", r"\.cuh?$", r"\b__(global|device|host)__\b"),
    _deciding("pytest", ("pytest",), runs_without_import=True),
    Technology(
        "Jest",
        npm=("@jest/globals",),
        signs=(_sign(_SCRIPT, r"\bjest\.(fn|mock|spyOn)\("),),
        runs_without_import=True,
    ),
    _marked("Cypress", r"\.cy\.[jt]sx?$", r"\bcy\.\w+\("),
    _library("Vitest", "", "vitest"),
    _language("Bash", "sh|bash", "shell", "shell scripting", least=10),
    _language("Assembly", "asm", "x86 assembly", "masm"),
    _language("HTML", "html", "html5", least=20),
    _language("CSS", "css|scss", "css3", "sass", least=20),
)


def _key(name: str) -> str:
    """Small letters and digits. "+" and "#" stay, because C, C++ and C# differ."""
    return "".join(char for char in name.casefold() if char.isalnum() or char in "+#")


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
        for name in (tech.name for tech in _ALL if tech.decides_claims)
        if (names_sdk or not name.endswith(" SDK"))
        and re.search(
            rf"(?<!\w){re.escape(name.removesuffix(' SDK').removesuffix(' client'))}(?!\w)",
            text,
            re.IGNORECASE,
        )
    )


def known_technologies() -> tuple[str, ...]:
    return tuple(tech.name for tech in _ALL)


LANGUAGES = frozenset(tech.name for tech in _ALL if tech.is_language)
