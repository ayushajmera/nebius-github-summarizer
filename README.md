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
| `NEBIUS_MODEL` | Yes | Nebius model ID (e.g., gpt-3.5-turbo or available model in your account) |
| `GITHUB_TOKEN` | No | GitHub personal access token (raises rate limit from 60 → 5000 req/hr) |

**Set environment variables before starting:**

```bash
export NEBIUS_API_KEY="your-nebius-api-key"
export NEBIUS_MODEL="your-model-id"

# Optional
export GITHUB_TOKEN="your-github-pat"
```

## Starting the Application

### Web interface (Streamlit)

```bash
streamlit run streamlit_app.py
```

A browser window will open with a form where you can:
- **Enter your Nebius API key** (in the "API Configuration" section)
- **Enter your model name** (in the "API Configuration" section)
- **Paste a GitHub repository URL**
- **Click "Summarize"**

The API key and model are passed directly from the UI to the backend. You do NOT need to set environment variables for Streamlit.

### API server (optional)

If you want to use the API directly (e.g., with Postman or cURL):

```bash
export NEBIUS_API_KEY="your-api-key"
export NEBIUS_MODEL="your-model-id"

uvicorn main:app --host 0.0.0.0 --port 8000
```

The server is now available at `http://localhost:8000`.

**For direct API calls, the API key and model are read from environment variables.** You pass only the `github_url` in the request body.

## Usage

### Option 1: Streamlit UI (easiest)

Just run:

```bash
streamlit run streamlit_app.py
```

Then enter your Nebius API key and model name in the form, paste a GitHub URL, and click Summarize.

### Option 2: Direct API calls (Postman / cURL)

First, set environment variables:

```bash
export NEBIUS_API_KEY="your-api-key"
export NEBIUS_MODEL="your-model-id"
```

Start the server:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```

Then make a POST request with only the `github_url`:

```bash
curl -X POST http://localhost:8000/summarize \
  -H "Content-Type: application/json" \
  -d '{"github_url": "https://github.com/psf/requests"}'
```

The API automatically uses the `NEBIUS_API_KEY` and `NEBIUS_MODEL` from your environment.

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
