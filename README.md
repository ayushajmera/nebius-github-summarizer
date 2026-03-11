# GitHub Repository Summarizer

A FastAPI service that accepts a GitHub repository URL and returns an LLM-generated summary of what the project does, the technologies used, and how it's structured.

## How It Works

1. Calls the GitHub API to fetch the repository's full file tree.
2. Filters out noise (binaries, lock files, `node_modules/`, etc.) and prioritises high-signal files (README, package manifests, top-level source files).
3. Fetches file contents concurrently, respecting a token-budget cap so the LLM context window is never exceeded.
4. Sends the curated context to an LLM and returns a structured JSON response.

## Requirements

* Python 3.10+
* A **Nebius Token Factory** API key
* *(Optional)* A GitHub personal access token to avoid GitHub's 60 req/hour unauthenticated rate limit

## Installation

```bash
# 1. Clone / copy the project
cd github-summarizer

# 2. Create and activate a virtual environment (recommended)
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt
```

## Configuration

Set environment variables before starting the server:

| Variable | Required | Description |
|---|---|---|
| `NEBIUS_API_KEY` | Yes | Nebius Token Factory API key |
| `GITHUB_TOKEN` | No | GitHub personal access token (raises rate limit from 60 → 5000 req/hr) |

**Only Nebius is supported; make sure `NEBIUS_API_KEY` is configured or entered in the UI.**

```bash
export NEBIUS_API_KEY="your-nebius-key-here"
# Optional
export GITHUB_TOKEN="your-github-pat"
```

## Starting the Application

### Web interface (Streamlit - standalone)

```bash
cd github-summarizer
streamlit run streamlit_app.py
```

A browser window will open with a simple form where you can paste a GitHub URL, enter your **Nebius API key**, and provide a **Model ID** (the model available in your Nebius account). The service will then analyze the repository and return a summary.


### API server (optional)

If you prefer to use the API directly or integrate with other clients:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

The server is now available at `http://localhost:8000`.


**Response (200 OK):**

```json
{
  "summary": "Requests is a simple, elegant HTTP library for Python...",
  "technologies": ["Python", "urllib3", "certifi", "charset-normalizer"],
  "structure": "Top-level package in src/requests/ with models, sessions, auth, and adapters. Tests live in tests/, docs in docs/."
}
```

### Health check

```bash
curl http://localhost:8000/health
```

### Error responses

```json
{
  "status": "error",
  "message": "Repository not found or is private."
}
```

## Design Decisions

### Context budget strategy

Large repos can have thousands of files — far more than any LLM context window allows. The service uses a layered filtering approach:

1. **Ignore by path**: Directories like `node_modules/`, `.git/`, `dist/`, `venv/` are skipped entirely.
2. **Ignore by extension**: Binary files, media, compiled output, and lock files are excluded.
3. **Prioritise by signal**: Files are ranked — READMEs and package manifests first, then top-level files, then source files by depth.
4. **Budget cap**: Content is accumulated in priority order up to `MAX_TOTAL_CHARS = 60,000` characters, so the LLM receives the most informative slice of the codebase.

### Why README + manifests first?

These files were *written for humans* and contain the highest information density about purpose, dependencies, and architecture. A `package.json` or `pyproject.toml` alone can identify the full technology stack; a README can explain the entire project.
