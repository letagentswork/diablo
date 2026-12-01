# Diablo HQ office (live company view)

`diablo/hq.py` writes `data/office.json`. The page (`/home/claude/hq/index.html`, one self-contained HTML file)
draws an isometric office around a pulsing "Diablo" core: 12 rooms (team.AGENTS + veyron, zonda, huayra, monza),
an owl at a desk per agent, a wall screen showing its current task, packets flying along the bus for recent messages.
Tap a room: left panel = lead chat (its last 10 bus messages + a "send a command" box that builds the Telegram
command to copy), right panel = now / weekly goals / approvals / health / counts. Phones get a 2-column card grid
and a bottom sheet.

## Functions
- `hq.snapshot(now=None) -> dict`: company (followers + goal pace, ₹/$ this month from Senna, pipeline, pending
  approvals, health from Valkyrie's `valkyrie_last`), `agents[]` (key, name, role, status
  working | idle | waiting-setup | problem, built, task, goals, approvals, messages, checks, commands, counts),
  `links` (last 30 bus messages, metadata only), `calendar` (next 3), `posts` (last 5 posted reels + views).
- `hq.write(path=None) -> Path`: writes `data/office.json` (~15 KB).
- `hq.record_ticks(lines)` (optional): stores each agent's latest "Name: ..." tick line, used as its screen text.
- `hq.scrub(text)`: helper that removes emails, phone numbers and token-like strings.

Local DB only: no LLM, no network. `health()` is never called. Status comes from Valkyrie's stored checks.
Privacy: leads are only counted by stage. No contact, name, payload or approval detail goes out. Emails, phones and
secret-looking strings are scrubbed from every text field.

## Schedule / wiring (lead)
At the end of every 2-hour check, after `team.tick_all()`:
```python
from . import hq
hq.record_ticks(team_lines)   # optional, the lines tick_all() returned
hq.write()                     # then commit data/office.json together with data/diablo.db
```
The page's "send a command" box builds `/ask <agent> <text>`. **That Telegram command doesn't exist yet.** Add it to
`team.handle_command` (e.g. `bus.post("owner", agent, text)`), or change `updCmd()` in the page. Per-agent chips
come from `team.COMMANDS`.

## Settings / env / deps
None. No new secrets on the Diablo side.

## IMPORTANT: data source and the Claude artifact sandbox
The page reads `GET https://api.github.com/repos/letagentswork/diablo/contents/data/office.json?ref=main`
(`Accept: application/vnd.github.raw`) with a fine-grained token the owner pastes once (kept in localStorage).
**Claude artifact pages block fetch() to other hosts (their CSP)**, so inside a published artifact the GitHub call
fails. When it does, the page shows a clear message. Options:
1. Open the HTML file directly in the phone browser (save it from the artifact, or host it privately). There, GitHub works.
2. Use the built-in Google Drive path: Diablo uploads office.json to Drive (drive.file scope already exists in
   `diablo.publish.drive`). The owner pastes the file ID under "Opened inside Claude?". The page then reads it
   through the viewer's Google Drive connector (`claude.use("mcp")`, tool `download_file_content`). For this, the
   lead must declare the capability after publishing:
   `{mcp: {servers: [{server: "Google Drive", tools: ["download_file_content"]}]}}`. This path is untested
   because no live connector was available here.
3. Demo mode (`#demo` or the "Try the demo" button) always works, using sample data marked as such.

## Owner checklist
1. GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token.
2. Resource owner **letagentswork**, Repository access **Only select repositories → diablo**.
3. Repository permissions → **Contents: Read-only** (nothing else). Generate, copy.
4. Open Diablo HQ → Connect → paste the token. It stays in that browser only. Use "Forget token" to remove it.

## Known limits
- Data is as fresh as the last 2-hour commit. The page polls every 60 s but only changes after a new commit.
- The fine-grained token expires (you choose 30–90 days or longer): make a new one when the page says 401.
- Only 12 rooms are drawn on desktop. On a phone, every agent appears as a card.
