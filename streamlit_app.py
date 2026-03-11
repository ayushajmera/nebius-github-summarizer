import streamlit as st
import os
import re
import httpx
import asyncio
import json

# reuse backend utilities where possible
from main import (
    parse_github_url,
    collect_repo_context,
    call_llm,
)

def _build_prompt(owner: str, repo: str, tree: str, files: str) -> str:
    return (
        f"Repository: https://github.com/{owner}/{repo}\n\n"
        f"## Directory tree (up to 300 files)\n```\n{tree}\n```\n\n"
        f"## Key file contents\n{files}"
    )

async def summarize_repo_async(github_url: str, api_key: str, model: str) -> dict:
    try:
        owner, repo = parse_github_url(github_url)
    except ValueError as e:
        return {"status": "error", "message": str(e)}

    try:
        tree_text, files_text = await collect_repo_context(owner, repo)
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        if code == 404:
            return {"status": "error", "message": "Repository not found or is private."}
        return {"status": "error", "message": f"GitHub API error {code}"}
    except Exception as e:
        return {"status": "error", "message": f"Failed to fetch repository: {e}"}

    prompt = _build_prompt(owner, repo, tree_text, files_text)

    try:
        result = await call_llm(prompt, api_key, model)
    except RuntimeError as e:
        return {"status": "error", "message": str(e)}
    except json.JSONDecodeError as e:
        return {"status": "error", "message": f"LLM returned invalid JSON: {e}"}
    except Exception as e:
        return {"status": "error", "message": f"LLM error: {e}"}

    technologies = result.get("technologies", [])
    if isinstance(technologies, str):
        technologies = [t.strip() for t in technologies.split(",")]

    return {
        "summary": result.get("summary", ""),
        "technologies": technologies,
        "structure": result.get("structure", ""),
    }

def summarize_repo(github_url: str, api_key: str, model: str) -> dict:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(summarize_repo_async(github_url, api_key, model))
    finally:
        loop.close()


def main():
    st.set_page_config(page_title="GitHub Repo Summarizer")
    st.title("GitHub Repository Summarizer")
    st.write("Enter the URL of a GitHub repository and get a quick overview of the project using an LLM.")

    st.subheader("API Configuration")
    api_key = st.text_input("Nebius API Key", type="password", placeholder="Enter your Nebius API key here")
    model = st.text_input("Model ID", placeholder="e.g., gpt-3.5-turbo or other available Nebius model")

    st.subheader("Repository")
    github_url = st.text_input("GitHub repository URL", placeholder="https://github.com/owner/repo")

    if st.button("Summarize"):
        if not github_url:
            st.warning("Please provide a GitHub URL.")
        elif not api_key:
            st.warning("Please provide your Nebius API key.")
        elif not model:
            st.warning("Please provide a Nebius model ID.")
        else:
            with st.spinner("Fetching and summarizing..."):
                result = summarize_repo(github_url, api_key, model)

            if result.get("status") == "error":
                st.error(result.get("message", "An error occurred"))
            else:
                st.subheader("Summary")
                st.write(result.get("summary", ""))

                st.subheader("Technologies")
                st.write(result.get("technologies", []))

                st.subheader("Structure")
                st.write(result.get("structure", ""))


if __name__ == "__main__":
    main()
