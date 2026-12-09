# OptiBot: help-center → Markdown → OpenAI vector store

Pulls every published article from `support.optisigns.com` through the Zendesk Help Center API, writes clean Markdown (`articles/<id>-<slug>.md`), and keeps an OpenAI vector store in sync, uploading only new or changed articles. The OptiBot assistant answers from that store.

## Setup
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.sample .env        # set OPENAI_API_KEY; VECTOR_STORE_ID can stay empty on the first run
```

## Run locally
```bash
python main.py --scrape-only            # Markdown only, no API key needed
python main.py --limit 30               # only the 30 most recently updated articles (or MAX_ARTICLES=30)
python main.py                          # scrape + sync (prints the vector store id on the first run)
python ask.py "How do I add a YouTube video?"   # query the bot from the terminal
python ask.py --chat                    # multi-turn; prints cached-token usage per reply
pytest -q                               # 22 tests: conversion, delta planning, upload, caching, job summary
```
Docker (runs once, exits 0):
```bash
docker build -t main.py .              # image tagged "main.py" so the spec's command works verbatim
docker run -e API_KEY=sk-... main.py                              # first run
docker run -e API_KEY=sk-... -e VECTOR_STORE_ID=vs_... main.py    # later runs (recommended)
docker run --env-file .env main.py                                # or take everything from .env
```

**Vector store ID.** `VECTOR_STORE_ID` is optional. Without it, the job reuses the store named *OptiBot Help Center* in your OpenAI account, or creates it on the very first run and logs `Set VECTOR_STORE_ID=vs_...`. Pass the ID once you have it: the name lookup creates a new store, and re-uploads everything, if the store is renamed in the dashboard, and picks the first match if two stores share the name. Use the same ID for the Playground assistant.

## How it works
- **Scrape:** `GET /api/v2/help_center/en-us/articles.json`, following `next_page`, skipping drafts.
- **Clean:** the code drops scripts, styles, nav and other chrome, plus Zendesk's styling spans, classes and `&nbsp;` padding. It keeps headings (ATX), lists, tables, images and code blocks; the code is taken as raw text, so syntax-highlighter markup can't leak through. TIP/NOTE boxes, which the help center draws as one-cell tables, become blockquotes, and YouTube embeds become links. In-page `#anchor` links are re-pointed at the heading slug they target, and root-relative links are made absolute. Each file starts with the title and an `Article URL:` line.
- **Delta:** each vector-store file carries the attributes `article_id`, `content_hash` (SHA-256 of the Markdown), `url` and `updated_at`. Each run lists the store, then compares hashes:
  - new article: **added**
  - changed hash: **updated** (the new file is uploaded first, and the old one is deleted only after the new one is embedded)
  - same hash: **skipped**
  - gone from the help center: removed
  
  The store itself holds the state, so the container needs no disk or database between runs.
- **Logs:** each run logs `RESULT added= updated= skipped= removed= failed=`, the files and chunks embedded, and writes `run_report.json`.

### Chunking strategy
The upload uses static chunks of **800 tokens with 200 tokens of overlap**, set explicitly on every file. Measured over all 399 articles, the median article is about 1,300 tokens (p90 is about 3,200), so a typical article becomes 2–3 chunks. An 800-token chunk is about the size of one help-center section: big enough to hold a full set of steps, small enough that a search lands on the right section rather than a whole long article. The 25% overlap keeps a numbered step from being cut away from the sentence that introduces it. The `Article URL:` line is written at both the top and the bottom of every file, so the first and last chunks always carry the URL the bot must cite. OpenAI doesn't report chunk counts, so the job computes them with `tiktoken`, using the same window and overlap.

## Daily job (GitHub Actions)
The job is hosted on GitHub Actions: it runs the same Docker image a container platform would, needs no server, and its logs are public. `.github/workflows/daily-sync.yml` runs at 02:00 UTC: it runs the tests, builds the Docker image, runs `main.py`, and uploads `run_report.json` plus the Markdown files as a build artifact (kept 30 days).

Setup:
1. Create a **public** repo (so reviewers can open the logs) and push: `git remote add origin https://github.com/<you>/<repo>.git && git push -u origin main`
2. **Settings → Secrets and variables → Actions**
   - *Secrets* tab → `OPENAI_API_KEY` = your key
   - *Variables* tab → `VECTOR_STORE_ID` = the `vs_...` id from your first local run (optional: if it's empty, the job finds the store by name)
3. **Actions** tab → enable workflows if asked → **daily-sync** → **Run workflow** to test it now. After that it runs on the schedule.
4. Open the run: the logs show `RESULT added= updated= skipped= ...`, the summary shows the run report, and **Artifacts** has the files.

GitHub pauses scheduled workflows after 60 days without commits to the repo; re-enable the workflow from the Actions tab.

**Job logs:** https://github.com/lchhieu/kbsync/actions/workflows/daily-sync.yml

## Assistant
I created it in the OpenAI Playground with the verbatim prompt in `prompts/system_prompt.txt` and the File Search tool attached to the vector store.

`ask.py` uses OpenAI prompt caching: the instructions and tool definition are byte-identical on every call, a stable `prompt_cache_key` routes requests to the same cache, and each reply logs `cached_tokens`. Caching starts at 1,024 prompt tokens, so it pays off mostly in `--chat`, where earlier turns are replayed via `previous_response_id`.

![OptiBot answering "How do I add a YouTube video?"](docs/screenshot.png)
