# Telegram UX: phone-first messages, button keyboard, voice notes, free alarm

The owner reads everything on a phone. Messages now use short lines, bold section heads, one idea per
line, numbers in bold, and details folded into an expandable quote (tap to open).

## What changed

| Where | Change |
|---|---|
| `diablo/fmt.py` (new) | Helpers: `esc`, `b`, `i`, `code`, `link`, `h(title, icon)`, `line(icon, text)`, `kv(label, value)`, `quote(lines)`, `fold(title, lines)` (expandable blockquote), `num`, `money(inr)` → `₹1,234`, `plain(text)` (setting names → plain English), `codeify`, `split(text, 3900)` (never cuts inside a tag or entity, re-opens tags it had to close), `clip`, `strip_tags`. Escaping is automatic: anything that isn't already `fmt.Html` gets escaped. |
| `telegram.send(text, buttons=None)` | When the text is `fmt.Html`, it is sent with `parse_mode=HTML`. If Telegram answers 400 "can't parse entities", the same words go out as plain text. Long text is split into several messages, buttons go on the last one. Plain `str` from agents is sent exactly as before (no parse mode), so nothing an agent writes can break a message. Same for `send_video` captions (clipped to 1,000 chars, tag-safe). |
| Keyboard | `buttons=telegram.MENU` shows a persistent reply keyboard: 📅 Calendar · ✅ Approvals / 🩺 Health · 💰 Money / 👥 Team · ❓ Help. Taps arrive as text and `poll()` maps them to `/calendar`, `/approvals`, `/health`, `/money`, `/team`, `/help`. It is sent with the morning message and with `/start` and `/help`. |
| Voice notes in | The owner sends a voice note → `poll()` downloads it, transcribes it with faster-whisper (CPU, `base.en`, reuses `production.voice.load_16k`), replies "🎙 Heard: …" and treats it as a command. "Make a reel about X" → `/make X`; "status", "pause", "health", "calendar", "money", "team", "goal", "post", "resume" in the first words → that command; anything else → help. Spoken "approve all" is deliberately not supported (a misheard word must not approve things). |
| Voice notes out | `telegram.send_voice(text)`: Kokoro TTS (reuses `production.voice.synthesize`) → OGG/Opus via ffmpeg → `sendVoice`. Used for an optional spoken morning summary. |
| Morning (`ceo.run_calendar_day`) | New `ceo.morning_text(...)`, sample below. Agent lines are folded and passed through `fmt.plain()`. |
| Digest (`team.send_digest`) | `team.digest_text(items)`: "3 things need your OK" + `1 · Ultima — Launch …` lines; buttons **✅ Approve all (3)** / **🔎 Review each**. Review each (`team.review_text`): bold title, agent name in italics, detail folded. |
| Reel approval | `ceo.approval_caption(...)`: reel number, bold title, hook, keyword (tap to copy), theme, fact-check and frame warnings, guide link, IG caption folded, "Approve → posts today · 19:00 IST". |
| Confirmations | "✅ **Approved** · Reel #9 / 📅 Posts today · 19:00 IST / Instagram + YouTube", "✅ **Posted** · Reel #9", "▶️ **On YouTube** · Reel #9 + link". |
| Valkyrie | Alert: one block per problem (icon + **check name**, detail, `Fix:` line, secret names in `<code>`). `/health`: counts, problems as blocks, "to connect" and "fine" folded. `morning()`: "Valkyrie: 1 urgent, 2 to watch — Meta token, …". New red alerts also ring the phone (see below). |
| `/status`, `/team`, HELP | Bold heads, one item per line; HELP is grouped by section (Reels, Approvals, Money, Team & health, Control). |

### Sample morning message (as the phone shows it)

```
☀️ Good morning · Mon 30 Nov            (bold)

🎯 Followers 12 / 1,000
🐢 Behind · +4/day (need 32)

📅 Today                                 (bold)
12:30 · Story
19:00 · Reel #9

👉 2 to approve · tap ✅ Approvals
Notes  ▸ (tap to open)

👥 Team                                  (bold)
🔴 1 problem · tap 🩺 Health
🔧 3 accounts to connect
Each agent  ▸ (tap to open)
  Senna · ₹0 so far this month · pipeline ₹0
  Testarossa · 0 new leads, waiting for pricing page link (see checklist)
  Ultima · waiting for store keys (see checklist)
  Miura · waiting for newsletter keys (see checklist)

[📅 Calendar] [✅ Approvals]
[🩺 Health]   [💰 Money]
[👥 Team]     [❓ Help]
```
The digest follows as a second message.

## Free "phone call" for red alerts: ntfy

A real phone call costs money (carriers) in every service, so Diablo uses **ntfy** instead. It is open
source, and the public server ntfy.sh is free with no account. `diablo/alarm.py`:
`ring(title, message, priority=5, tags=None) -> bool` publishes JSON to `https://ntfy.sh/`
(`{"topic", "title", "message", "priority": 5, "tags": ["rotating_light"]}`). This is ntfy's documented JSON
publish, the same as `POST /<topic>` with Title/Priority/Tags headers, but it keeps emoji and UTF-8 safe.
Valkyrie calls it only for **new** red alerts (the same de-duplication as the Telegram alert), and
`ring` sends at most **3 a day** (IST). Nothing happens until `NTFY_TOPIC` is set.

Priority 5 (max) on Android gives long vibration bursts and a pop-over notification. You can let that
notification channel override Do Not Disturb and give it an alarm-style sound (steps below).

### Owner steps (5 minutes, free)
1. Make a secret topic name. It works as the password, so make it long and random. On your PC run
   `python -c "import secrets; print('diablo-' + secrets.token_urlsafe(18))"` and copy the result.
2. GitHub → your diablo repo → Settings → Secrets and variables → Actions → New repository secret →
   Name `NTFY_TOPIC`, Value = the name from step 1 → Add secret.
3. Phone: install **ntfy** (Google Play / F-Droid / App Store) → open it → **+** → paste the same topic
   name → Subscribe. Leave the server as ntfy.sh.
4. Android: Settings → Apps → ntfy → Notifications → **Max priority** channel → turn on
   **Override Do Not Disturb**, and set Sound to a loud alarm tone. Also turn off battery optimisation for
   ntfy (Settings → Apps → ntfy → Battery → Unrestricted) so alerts arrive instantly.
5. Test from your PC: `curl -H "Priority: 5" -d "test alarm" https://ntfy.sh/<your topic>`. Your phone should ring.

**iPhone note:** iOS does not let normal app notifications break through Do Not Disturb or silent mode.
ntfy's release notes mention critical alerts for priority 5 in newer iOS builds. If your app version
doesn't offer this, add ntfy to your Focus mode's allowed apps instead.

Limits: on ntfy.sh, anonymous use is limited to 250 messages a day per IP. We send at most 3. Anyone who
knows the topic can read or post to it, so never share it and don't put it in a message.

## Settings and secrets

| Name | Kind | Default | Meaning |
|---|---|---|---|
| `NTFY_TOPIC` | GitHub secret | (unset = no alarm) | Secret ntfy topic for red-alert rings |
| `telegram.voice_morning` | settings.yaml | `false` | Also send the morning summary as a voice note (Kokoro; adds ~20-40 s CPU to the 06:00 run) |
| `telegram.whisper_model` | settings.yaml | `base.en` | faster-whisper model for owner voice notes (`tiny.en` is faster) |
| `alarm.max_per_day` | settings.yaml | `3` | Max ntfy rings per IST day |
| `alarm.server` | settings.yaml | `https://ntfy.sh` | Self-hosted ntfy server if you ever run one |

Lead: optionally add to `config/settings.yaml` (all keys are optional, and the code uses the defaults above):
```yaml
telegram:
  voice_morning: false
  whisper_model: base.en
alarm:
  max_per_day: 3
```
Add `NTFY_TOPIC: ${{ secrets.NTFY_TOPIC }}` to the env of the workflows that run the 2-hour check.

No new dependencies: `faster-whisper`, `kokoro-onnx`, `soundfile` and ffmpeg (with libopus, as shipped on
ubuntu-latest) are already used.

## Known limits
- The bot only hears voice notes when a run polls Telegram (the hourly check or `listen()`), so replies
  can take up to an hour, the same as typed commands. Bots can download files up to 20 MB, which is
  plenty for voice notes.
- Whisper adds a model download (~140 MB for `base.en`, cached in `~/.cache`) on the first voice note of a run.
- Expandable blockquotes need a recent Telegram app. Older apps show the quote opened.

## Owner checklist
1. (Optional, recommended) Set up the ntfy alarm: steps 1-5 above (`NTFY_TOPIC` secret + ntfy app).
2. Send `/start` to the bot once, so the button keyboard appears.
3. (Optional) Ask the lead to set `telegram.voice_morning: true` if you want a spoken morning summary.
