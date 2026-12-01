# Diablo: CEO agent for Let Agents Work

Diablo runs the Let Agents Work content pipeline: it finds what's going viral in the
AI-agents niche, turns it into an original faceless reel, gets your approval on
Telegram, posts it, answers comments and learns from the results.

## Status

| Stage | What it does | Status |
|---|---|---|
| 1. Brain | research → hook bank → strategy → script → fact-check → guide | ✅ built |
| 2. Production | voiceover, anime frames, frame check, word-timed captions, cover, render | next |
| 3. Approval | Telegram bot: preview reel, Yes/No, commands to Diablo | planned |
| 4. Publishing | Instagram Reels + YouTube Shorts at peak time | planned |
| 5. Engagement | comment replies, keyword → guide DM | planned |
| 6. Learning | 3-day analytics, remake hits, lessons into the content map | planned |
| ★ Hook testing | remake a reel with 3 new hooks, post as Instagram **trial reels** (non-followers only), pick the winner, save the lesson | ✅ built (needs stage 2 videos) |

## Setup (once)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then fill in the values
```

1. Get a free Gemini API key at aistudio.google.com (sign in as letagentswork@gmail.com) and put it in `.env` as `GEMINI_API_KEY`.
2. Put the Meta App ID and App secret in `.env`.
3. Generate a fresh token in the Graph API Explorer (same 7 permissions as before),
   paste it as `META_SHORT_LIVED_TOKEN`, then run:
   ```bash
   python -m diablo setup-meta
   ```
   This saves long-lived tokens and your Instagram user ID to `.env`.

## Daily use

```bash
python -m diablo daily                 # full stage-1 run
python -m diablo daily --topic "..."   # force a topic
python -m diablo status                # what's in the database
python -m diablo show 1                # see reel 1's plan, script and fact-check
```

Step by step: `research`, `hooks`, `plan`, `script REEL_ID`.

Trial-reel hook testing:

```bash
python -m diablo variants 1            # 3 new hooks for reel 1
python -m diablo post-trial 4 out.mp4  # post variant 4 as a trial reel
python -m diablo trial-results 1       # after 48h: winner + lesson
```

With `graduation: MANUAL` (default) nothing reaches your followers until you tap
"Share to followers" on the winner in Instagram. Diablo tells you which one.

## Skills

`.claude/skills/` holds 25 agent skills used to build and tune Diablo (video, captions, hooks,
publishing, brand kit, carousels, stories, orchestration, analytics). Their key rules are
distilled into `diablo/craft.py`, which every prompt uses.

## Files

- `config/settings.yaml`: brand voice, schedule, outlier rules, style, models
- `config/competitors.csv`: the 25 accounts to watch (from the Competitor Watchlist sheet)
- `data/diablo.db`: SQLite database (competitor reels, hook bank, content map, reels, lessons)
- `guides/`: the free guides sent to people who comment the keyword
- `.env`: secrets. Never share or commit it.

## Tests

```bash
python -m pytest -q    # offline, no API keys needed
```
