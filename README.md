# GitHub Repository Summarizer

Ever wanted to instantly understand what a GitHub project does without digging through dozens of files? This tool does exactly that. Point it at any public GitHub repo and it comes back with a plain-English summary of the project, the tech stack it uses, and how the code is laid out.

It's built with FastAPI and uses an LLM via Nebius to generate the summary.

## How It Works

It's pretty straightforward under the hood. First it hits the GitHub API to grab the repo's file tree. Then it ignores the stuff that doesn't matter, like binaries, lock files, node_modules, and build artifacts. After that it picks out the most useful files like the README, package manifests, and top-level source files and fetches their contents. Finally it bundles all of that into a prompt, sends it to an LLM, and returns a clean structured summary.

The whole thing is designed to work within LLM context limits, so even large repos won't cause issues.

## What You'll Need

- Python 3.10 or newer
- A Nebius Token Factory API key (get one at https://studio.nebius.ai/)
- A GitHub personal access token is optional but recommended. Without one, GitHub limits you to 60 API requests per hour which can be a problem for larger repos.

## Getting Started

### 1. Install dependencies

```bash
cd github-summarizer

# Create a virtual environment to keep things tidy
python3 -m venv .venv

# Activate it
source .venv/bin/activate        # Linux / macOS
.venv\Scripts\Activate.ps1       # Windows PowerShell
.venv\Scripts\activate.bat       # Windows Command Prompt

# Install
pip install -r requirements.txt
```

### 2. Set your API keys

One thing that trips people up: you need to set these in the same terminal window where you start the server. If you set them in a different window, the server simply won't see them.

**Windows PowerShell (recommended)**

```powershell
$env:NEBIUS_API_KEY = "your-nebius-api-key"
$env:NEBIUS_MODEL   = "moonshotai/Kimi-K2.5"
$env:GITHUB_TOKEN   = "your-github-token"   # optional
```

Not sure if they're set correctly? Double-check before starting:

```powershell
echo $env:NEBIUS_API_KEY
echo $env:NEBIUS_MODEL
```

Want them to stick permanently so you never have to set them again? Run this once and then open a fresh terminal:

```powershell
[System.Environment]::SetEnvironmentVariable("NEBIUS_API_KEY", "your-nebius-api-key", "User")
[System.Environment]::SetEnvironmentVariable("NEBIUS_MODEL",   "moonshotai/Kimi-K2.5",  "User")
```

**Windows Command Prompt**

```cmd
set NEBIUS_API_KEY=your-nebius-api-key
set NEBIUS_MODEL=moonshotai/Kimi-K2.5
```

**Linux / macOS**

```bash
export NEBIUS_API_KEY="your-nebius-api-key"
export NEBIUS_MODEL="moonshotai/Kimi-K2.5"
export GITHUB_TOKEN="your-github-token"   # optional
```

Here's a quick reference for all the variables:

| Variable | Required | What it's for |
|---|---|---|
| `NEBIUS_API_KEY` | Yes | Your Nebius API key |
| `NEBIUS_MODEL` | Yes | The model to use, e.g. moonshotai/Kimi-K2.5 |
| `GITHUB_TOKEN` | No | Bumps GitHub's rate limit from 60 to 5,000 requests per hour |

### 3. Start the server

Run this in the same terminal window where you set the variables:

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000
```

If everything is set up correctly you'll see:

```
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

## Don't Want to Set Anything Up?

If you just want to try it out without installing anything or touching a terminal, there's a live version already deployed. Head over to https://ayush-git-summarizer.streamlit.app/, enter your Nebius API key, model name, and a GitHub URL, and you're done. No setup, no environment variables, no server to run.

## Trying It Out

### Using Postman

Create a new request in Postman and set the method to POST with the URL set to `http://localhost:8000/summarize`. Under the Headers tab add `Content-Type` with the value `application/json`. Then go to the Body tab, select raw, and pick JSON from the dropdown. Paste this as the body and hit Send:

```json
{
  "github_url": "https://github.com/psf/requests"
}
```

One thing worth knowing: don't add `NEBIUS_API_KEY` or `NEBIUS_MODEL` as headers in Postman. Those live on the server side, not in the request. If you're seeing an "API key not set" error, the fix is in your terminal, not in Postman.

### Using cURL

```bash
curl -X POST http://localhost:8000/summarize \
  -H "Content-Type: application/json" \
  -d '{"github_url": "https://github.com/psf/requests"}'
```

### Using the Streamlit UI locally

If you'd rather use a visual interface, just run:

```bash
streamlit run streamlit_app.py
```

A browser window will open where you can type in your API key, model name, and GitHub URL. No terminal variables needed for this one.

## What You Get Back

A successful request returns something like this:

```json
{
  "summary": "Requests is a simple, elegant HTTP library for Python...",
  "technologies": ["Python", "urllib3", "certifi", "charset-normalizer"],
  "structure": "Top-level package in src/requests/ with models, sessions, auth, and adapters. Tests live in tests/, docs in docs/."
}
```

If something goes wrong you'll get a clear error message:

```json
{
  "status": "error",
  "message": "Repository not found or is private."
}
```

You can also hit the health check endpoint to confirm the server is running:

```bash
curl http://localhost:8000/health
```

## Something Not Working?

Here are the most common issues and how to fix them:

| What you're seeing | Why it's happening | How to fix it |
|---|---|---|
| `NEBIUS_API_KEY environment variable not set` | You set the variable in a different terminal | Set it again in the same window where you run uvicorn |
| `503 Service Unavailable` | API key is wrong or missing | Run `echo $env:NEBIUS_API_KEY` to check it's actually set |
| GitHub 403 / rate limit error | Too many requests without a token | Add a `GITHUB_TOKEN` to your environment |
| `Repository not found` | The URL is wrong or the repo is private | Double-check the URL and make sure the repo is public |

## Under the Hood

One of the trickier parts of this project is that big repos can have thousands of files, and you can't just dump all of that into an LLM prompt. The solution is a layered filtering approach.

First, it skips the noise entirely. Directories like `node_modules/`, `.git/`, `dist/`, and `venv/` are ignored outright, along with binaries, media files, compiled output, and lock files. Then it ranks what's left. READMEs and package manifests like `package.json` or `pyproject.toml` are fetched first because they're written for humans and pack in a lot of useful information. Shallow source files come next, deeper ones last. Finally, content is added to the prompt in priority order until it hits a cap of 60,000 characters, so the LLM always gets the most informative slice of the codebase.

The thinking behind this is simple: a good README plus a couple of config files will tell you more about a project than a hundred random source files ever could.
