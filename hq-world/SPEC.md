# Diablo HQ — sky world, built on Skyborne (Apache-2.0)

Owner's decisions: build the HQ world on Skyborne's open-source 3D city (reference clone at /tmp/refsky/skyborne,
web page source in page/src, build in page/build.js, three 0.170) and use **Orbit-style robots**. Keep usage
lean: read the code you need, change what you must, max 3 screenshot-polish rounds.

## Licence and naming (must)
- Apache-2.0: keep LICENSE, add NOTICE saying "Diablo HQ world is based on Skyborne by Mirza Ishraq Yeahia
  (Apache-2.0, https://github.com/ishraq21/skyborne). Modified by Let Agents Work." plus the third-party notices
  already in Skyborne's NOTICE (three.js, fonts).
- Remove the Skyborne NAME and the Skybot LOGO everywhere in the UI (title, header, favicon, "Skyborne by …",
  "Follow on X", GitHub button). Our name: **Diablo HQ** · Let Agents Work. A small "Based on Skyborne (Apache-2.0)"
  credit line in an About/info popover is fine and required.
- Robots are no longer "Skybots": call them by agent name; the species can be "Orbits".

## What the world shows (data)
Source = Diablo's `data/office.json` (schema: /home/claude/diablo/diablo/hq.py `snapshot()`; sample: the demo data in
/home/claude/diablo/diablo/publish/hq_site/index.html — reuse it). Load order: embedded Demo (default) → Connect with
a GitHub read-only token (same flow, same localStorage key with try/catch, same API call as the old page) →
`?data=<url>`. Refresh every 60 s. Replace Skyborne's live/recorded-session feed with an adapter module that maps:
- **City Hall** → **Diablo Tower** (the CEO). Golden dome → keep the dome but in brand style (mint + gold), with a
  Let Agents Work sign.
- **Districts (islands)** = departments of the Let Agents Work company:
  Content Studio (Diablo's reel pipeline: show today's reels/carousels/stories as the island's work), Money
  (Senna, Monza, Ultima, Carrera), Growth (Chiron, Miura, Huayra, Zonda, Veyron), Ops (Valkyrie, Enzo), Offdefault
  Desk (Testarossa). Plus company islands **Offdefault** and **StayEdge** ("coming soon", dimmed, sign) and one empty
  plot "Your next company". Island name labels like Skyborne's ("Money · 4 agents · ₹1,240").
- **Robots** = agents (one each, the lead of their island = the first listed). Status → eye colour: working mint
  #3DFFB3, needs you amber, problem red, idle/asleep dim. Current task → the floating label and the prop:
  Senna coins, Monza calculator/wallet, Ultima box/package, Carrera handshake/megaphone, Chiron paper plane,
  Miura megaphone/newsletter, Huayra magnifying glass, Zonda trophy, Veyron camera, Valkyrie med-kit/cross,
  Enzo spanner/flask, Testarossa briefcase, Diablo crown/clipboard.
- **Bus messages** (office.json messages) → robot A walks (or beams) to robot B's island carrying a glowing envelope,
  using Skyborne's walking/bridge/beam systems. In Demo, simulate one every ~6 s.
- **Approvals waiting** → Skyborne's "Needs you" banner + beam to Diablo Tower; the console card shows title +
  agent with **Approve / Skip** buttons that call `window.diabloDecide(id, approve)` — implement it as: if
  `window.DIABLO_RELAY` is set, POST {id, approve} to `${DIABLO_RELAY}/decide` (future); otherwise open Telegram
  (`https://t.me/` + bot username if known, else show "Approve in Telegram" toast). Don't build the backend.
- **Console** (right panel / bottom sheet on phone) = Diablo's numbers: followers vs 1,000 goal, ₹ this month,
  approvals waiting, health, AI usage; tabs: Agents (list like Skyborne's sessions), Messages (bus log), Settings.
- Celebrations: confetti + victory dance when a reel was posted recently, a sale happened, or a goal was hit.
- **Tower grows**: Diablo Tower gets one extra floor per 100 followers (cap 12); island buildings grow with their
  agent's activity (Skyborne already grows towers with tokens — reuse).
- Keep Skyborne's time of day (follow the viewer's clock, IST for the owner), cars/monorail/blimp (blimp shows
  "LET AGENTS WORK"), sounds (off by default), **Reel mode (9:16)**, and **Safe to film** (hide ₹ amounts, lead
  names/emails, message bodies).
- Big-number overlay for reels (like the "tiny planet" reel): in Reel mode a toggle shows animated counters:
  reels posted, messages between agents, approvals done, followers.

## Orbit robots (must)
Restyle Skyborne's robot (page/src/04-robot.js) into **Orbit**, our mascot: a snowy-owl robot. Rounded white/cream
body, owl head with two small ear tufts, big round visor/screen eyes (keep the status-colour eyes), tiny beak, small
wing-arms, short legs. Each agent wears its own accent colour (scarf/stripe/visor rim); Diablo is darker (ink body,
pink/red accent, little crown or headset). Keep Skyborne's animations (walk, wave, think lights, dance, props).

## Brand
Terminal Mint: ink #0A0A0A, mint #3DFFB3, pink #FF3D7F, paper #F6F4EE. Fonts: Space Grotesk (UI) + JetBrains Mono
(numbers) via Google Fonts or the bundled fonts. Keep Skyborne's soft pastel sky/islands look but shift the accent
colours to ours (mint roads lines, pink signage), so it still looks like the reels the owner liked.

## Output
Folder `/home/claude/hqworld2/<variant>/` containing `index.html` + `assets/` (a static site that works when opened
from GitHub Pages under /guides/hq/ and from a single folder; relative paths). Keep total < 6 MB.
Screenshots via Playwright headless Chromium with WebGL (`--use-gl=angle --use-angle=swiftshader
--enable-unsafe-swiftshader --ignore-gpu-blocklist`; chrome-headless-shell at
/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell; Skyborne's own
tests/smoke.js shows how they drive it): `shot_desktop.png` 1440x900, `shot_phone.png` 390x844@2x,
`shot_zoom.png` (close on a robot at work), `shot_reel.png` (Reel mode 9:16). Look at them with Read; fix what's
ugly. Write NOTES.md (what changed vs Skyborne, file size, known limits). Do not publish, do not touch
/home/claude/diablo.
