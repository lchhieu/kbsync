# Help-center

Scrapes every published article from `support.optisigns.com` (Zendesk Help Center API), writes clean Markdown to `articles/<id>-<slug>.md`, and keeps an OpenAI vector store in sync, uploading only new or changed articles. And the system answers from that store.

## Setup
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.sample .env      # set OPENAI_API_KEY; VECTOR_STORE_ID may stay empty on the first run
```

## Run locally
```bash
python main.py                    # scrape + sync; logs added/updated/skipped and files/chunks embedded
python main.py --scrape-only      # Markdown only, no API key needed
python main.py --limit 30         # newest 30 articles only (or MAX_ARTICLES=30)
python ask.py --chat              # ask OptiBot from the terminal (uses prompt caching)
pytest -q                         # 23 tests
```
Docker (runs once, exits 0):
```bash
docker build -t main.py .
docker run -e API_KEY=sk-... -e VECTOR_STORE_ID=vs_... main.py
```
`VECTOR_STORE_ID` is optional: without it the job reuses the store named *OptiBot Help Center*, or creates it on the first run and logs its id. Pass the id once you have it.

## How it works
- **Clean:** drops scripts, styles, nav and Zendesk styling; keeps headings, lists, tables, images and code blocks (as raw text). TIP/NOTE boxes become blockquotes, video embeds become links, `#anchor` links are re-pointed at their heading, and root-relative links are made absolute. Each file starts and ends with an `Article URL:` line for citations.
- **Delta:** every vector-store file is tagged with `article_id` and `content_hash` (SHA-256 of the Markdown). Each run compares against those tags: new → **added**; changed hash → **updated** (the old file is deleted only after the new one is embedded); same hash → **skipped**; gone upstream → removed. The store is the only state, so the container needs no disk between runs.
- **Chunking:** static, **800 tokens with 200 overlap**. The median article is about 1,300 tokens (p90 about 3,200), so most become 2–3 chunks of roughly one help-center section each: large enough for a full set of steps, small enough for precise retrieval. The overlap keeps a step attached to the sentence that introduces it. OpenAI doesn't report chunk counts, so the job computes them with `tiktoken` using the same window.

## Daily job
GitHub Actions (`.github/workflows/daily-sync.yml`) runs the tests, then the Docker image, every day at 02:15 UTC. Each run publishes a summary (status, counts, changed articles) and attaches `run_report.json` and the Markdown files as an artifact. Setup steps: [docs/github-actions.md](docs/github-actions.md).

**Job logs:** https://github.com/lchhieu/kbsync/actions/workflows/daily-sync.yml

## Assistant
Created in the OpenAI Playground with the verbatim prompt in `prompts/system_prompt.txt` and File Search attached to the vector store.

![OptiBot answering "How do I add a YouTube video?"](docs/screenshot.png)
