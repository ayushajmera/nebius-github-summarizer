"""
GitHub Repository Summarizer API
POST /summarize — fetches a GitHub repo and returns an LLM-generated summary.
"""

import os
import re
import httpx
import asyncio
import json
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
from typing import Optional  # needed for optional API key/model

# we only support Nebius now, so no Optional provider


app = FastAPI(title="GitHub Repo Summarizer", version="1.0.0")

# allow cross-origin requests from the Streamlit frontend or any other client
from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

NEBIUS_API_KEY = os.getenv("NEBIUS_API_KEY")
NEBIUS_MODEL = os.getenv("NEBIUS_MODEL")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")  # optional – raises rate limits

# we always use Nebius when the key is provided
LLM_PROVIDER = "nebius" if NEBIUS_API_KEY else None
LLM_MODEL = NEBIUS_MODEL

# ---------------------------------------------------------------------------
# GitHub helpers
# ---------------------------------------------------------------------------

GITHUB_API = "https://api.github.com"

IGNORE_DIRS = {
    "node_modules", ".git", "__pycache__", ".pytest_cache", "dist", "build",
    ".next", ".nuxt", "vendor", "venv", ".venv", "env", ".env",
    "coverage", ".nyc_output", "target", "out", ".idea", ".vscode",
}

IGNORE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".bmp",
    ".mp3", ".mp4", ".wav", ".ogg", ".mov", ".avi",
    ".pdf", ".zip", ".tar", ".gz", ".rar", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".wasm",
    ".lock", ".map", ".pyc", ".pyo", ".class",
    ".ttf", ".woff", ".woff2", ".eot",
    ".db", ".sqlite", ".sqlite3", ".sum",
}

HIGH_VALUE_FILENAMES = {
    "readme.md", "readme.rst", "readme.txt", "readme",
    "package.json", "pyproject.toml", "setup.py", "setup.cfg",
    "cargo.toml", "go.mod", "build.gradle", "pom.xml",
    "composer.json", "gemfile", "gemfile.lock",
    "dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "requirements.txt", "requirements-dev.txt",
    "makefile", ".github",
}

MAX_FILE_CHARS = 3_000
MAX_TOTAL_CHARS = 60_000


def _gh_headers() -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if GITHUB_TOKEN:
        h["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return h


def parse_github_url(url: str) -> tuple[str, str]:
    url = url.rstrip("/")
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/.*)?$", url)
    if not m:
        raise ValueError(f"Cannot parse GitHub URL: {url}")
    return m.group(1), m.group(2)


async def fetch_tree(client: httpx.AsyncClient, owner: str, repo: str) -> list[dict]:
    r = await client.get(f"{GITHUB_API}/repos/{owner}/{repo}", headers=_gh_headers())
    r.raise_for_status()
    default_branch = r.json().get("default_branch", "main")
    r = await client.get(
        f"{GITHUB_API}/repos/{owner}/{repo}/git/trees/{default_branch}",
        headers=_gh_headers(),
        params={"recursive": "1"},
    )
    r.raise_for_status()
    return r.json().get("tree", [])


def _is_ignored(path: str) -> bool:
    parts = path.split("/")
    for part in parts[:-1]:
        if part.lower() in IGNORE_DIRS:
            return True
    filename = parts[-1].lower()
    for ext in IGNORE_EXTENSIONS:
        if filename.endswith(ext):
            return True
    return False


def _priority(path: str) -> int:
    lower = path.lower()
    filename = lower.split("/")[-1]
    depth = path.count("/")
    if filename in HIGH_VALUE_FILENAMES or lower in HIGH_VALUE_FILENAMES:
        return 0
    if depth == 0:
        return 1
    if depth == 1:
        return 2
    if filename.endswith((".py", ".ts", ".js", ".go", ".rs", ".java", ".rb", ".php", ".cs")):
        return 3
    if filename.endswith((".md", ".rst", ".txt", ".toml", ".yaml", ".yml", ".json")):
        return 4
    return 5 + depth


async def fetch_file(client: httpx.AsyncClient, owner: str, repo: str, path: str) -> str | None:
    url = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{path}"
    try:
        r = await client.get(url, headers=_gh_headers(), timeout=10)
        if r.status_code == 200:
            text = r.text
            if "\x00" in text[:1024]:
                return None
            return text
    except Exception:
        pass
    return None


async def collect_repo_context(owner: str, repo: str) -> tuple[str, str]:
    async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
        tree_items = await fetch_tree(client, owner, repo)
        blobs = [item for item in tree_items if item.get("type") == "blob"]

        all_paths = [item["path"] for item in blobs]
        tree_text = "\n".join(sorted(all_paths)[:300])

        candidates = [
            item for item in blobs
            if not _is_ignored(item["path"]) and int(item.get("size", 0)) < 200_000
        ]
        candidates.sort(key=lambda x: _priority(x["path"]))

        sem = asyncio.Semaphore(20)

        async def guarded_fetch(path):
            async with sem:
                return path, await fetch_file(client, owner, repo, path)

        tasks = [guarded_fetch(item["path"]) for item in candidates[:60]]
        results = await asyncio.gather(*tasks)

        parts = []
        total = 0
        for path, content in results:
            if content is None:
                continue
            snippet = content[:MAX_FILE_CHARS]
            entry = f"\n### {path}\n```\n{snippet}\n```\n"
            if total + len(entry) > MAX_TOTAL_CHARS:
                break
            parts.append(entry)
            total += len(entry)

        return tree_text, "".join(parts)


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a software engineer analysing a GitHub repository.
Given a directory tree and key file contents, produce a structured JSON response with exactly these three fields:

{
  "summary": "<A clear, human-readable paragraph explaining what the project does and its main purpose>",
  "technologies": ["<tech1>", "<tech2>", ...],
  "structure": "<A brief description of the project layout and how the code is organised>"
}

Rules:
- Return ONLY valid JSON, no markdown fences, no extra text.
- technologies must be a JSON array of strings.
- Keep summary under 200 words.
- Keep structure under 100 words.
"""


def _build_prompt(owner: str, repo: str, tree: str, files: str) -> str:
    return (
        f"Repository: https://github.com/{owner}/{repo}\n\n"
        f"## Directory tree (up to 300 files)\n```\n{tree}\n```\n\n"
        f"## Key file contents\n{files}"
    )


async def call_nebius(prompt: str, api_key: str, model: str) -> dict:
    # use Nebius Token Factory base URL as per their documentation
    from openai import AsyncOpenAI
    client = AsyncOpenAI(
        api_key=api_key,
        base_url="https://api.tokenfactory.nebius.com/v1/",
    )
    resp = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    )
    raw = resp.choices[0].message.content.strip()
    raw = re.sub(r"^```json\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    return json.loads(raw)


async def call_llm(prompt: str, api_key: Optional[str] = None, model: Optional[str] = None) -> dict:
    # Use provided credentials, fall back to environment variables
    final_api_key = api_key or NEBIUS_API_KEY
    final_model = model or NEBIUS_MODEL
    
    if not final_api_key:
        raise RuntimeError("NEBIUS_API_KEY environment variable not set and no api_key provided.")
    if not final_model:
        raise RuntimeError("NEBIUS_MODEL environment variable not set and no model provided.")
    return await call_nebius(prompt, final_api_key, final_model)


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

class SummarizeRequest(BaseModel):
    github_url: str
    api_key: Optional[str] = None
    model: Optional[str] = None

    @field_validator("github_url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        if not v.startswith("https://github.com/"):
            raise ValueError("github_url must start with https://github.com/")
        return v.strip()


@app.post("/summarize")
async def summarize(req: SummarizeRequest):
    try:
        owner, repo = parse_github_url(req.github_url)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(e)})

    try:
        tree_text, files_text = await collect_repo_context(owner, repo)
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        if code == 404:
            return JSONResponse(status_code=404, content={"status": "error", "message": "Repository not found or is private."})
        return JSONResponse(status_code=502, content={"status": "error", "message": f"GitHub API error {code}"})
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": f"Failed to fetch repository: {e}"})

    prompt = _build_prompt(owner, repo, tree_text, files_text)

    try:
        result = await call_llm(prompt, req.api_key, req.model)
    except RuntimeError as e:
        return JSONResponse(status_code=503, content={"status": "error", "message": str(e)})
    except json.JSONDecodeError as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": f"LLM returned invalid JSON: {e}"})
    except Exception as e:
        return JSONResponse(status_code=502, content={"status": "error", "message": f"LLM error: {e}"})

    technologies = result.get("technologies", [])
    if isinstance(technologies, str):
        technologies = [t.strip() for t in technologies.split(",")]

    return JSONResponse(status_code=200, content={
        "summary": result.get("summary", ""),
        "technologies": technologies,
        "structure": result.get("structure", ""),
    })


@app.get("/health")
async def health():
    return {"status": "ok", "llm_provider": LLM_PROVIDER, "model": LLM_MODEL}
