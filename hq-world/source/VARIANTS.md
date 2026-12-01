# Diablo HQ: building a variant

The foundation lives here in `base/`. A variant is one small file, `variants/<name>.js`, that changes the scene
(where the islands float, the sky and light, colours, extra scenery). The data adapter, the Orbit robots, the
console, approvals, messages, celebrations and Reel mode are shared and need no changes.

```
cd base
PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm ci        # once (three 0.170, esbuild, 2 fonts, Playwright)
node build.js v2                                 # variants/v2.js -> ../v2/index.html + ../v2/assets/
node tools/check.js ../v2                        # smoke test (file://, software WebGL); exit 1 on failure
node tools/shots.js ../v2                        # shot_desktop / shot_phone / shot_zoom / shot_reel.png
```

`tools/*` use Playwright's Chromium headless shell at `/opt/pw-browsers/...` (override with `HQ_CHROME=<path>`).
`HQ_BOT=diablo node tools/shots.js ../v2 zoom` picks the Orbit for the close-up.

The output is a static folder (about 1.1 MB): the app and three.js are bundled into `index.html`, so it runs from
any path (GitHub Pages `/guides/hq/`) and even from disk. Only fonts, icons and licenses sit in `assets/`.

## The variant file

```js
// @title Diablo HQ · My Variant          <- the page title (optional)
const HQ_VARIANT_DEF = {
  THEME: { ... },        // merged over the defaults in src/00-config.js (objects deep, arrays/values replaced)
  LAYOUT: { ... },
  AGENT_LOOK: { ... },
  decorate(api) { ... }, // optional: build extra scenery once the world exists
};
```

It is put at the top of the app module, so it may use `THREE` and any helper, but must not `import`.

### THEME (src/00-config.js)

| Knob | What it changes | Used in |
| - | - | - |
| `name`, `company` | Wordmark, flag, tower ring, reel and boot titles | 02-world, 06-ui, 07-diablo |
| `reelLeft`, `reelRight` | Reel watermark corners | 07-diablo (boot) |
| `blimp`, `towerSign` | Text painted on the blimp; the tower's rooftop sign and holo ring | 03b-transit, 02-world |
| `css.*` | Brand colours as CSS strings (ink, mint, pink, paper, gold, amber) for painted signs | 02/03a/07 |
| `c.*` | The same as numbers for 3D: `glow` (holograms, pads, beams, tethers, monorail guide), `road` (road dashes), `sign` (gate bands, kiosk signs, monorail stripe, blimp fins), `signBg`/`signText`/`board` (painted signs, billboards), `dome`/`domeRib` (Diablo Tower) | 02, 03*, 04 |
| `eye`, `status`, `statusCss` | Orbit eye colours per state; status lights; console dots | 04-robot, 06-ui |
| `confetti` | Confetti colours | 02-world |
| `grass`, `grassDark` | Island grass | 02-world |
| `sky.day / sky.sunset / sky.night` | Any field of the light presets: `top`, `bottom`, `glow`, `fog`, `fogD`, `hemiS`, `hemiG`, `hemiI`, `envI`, `sunC`, `sunI`, `sunEl`, `sunAz`, `night`, `exposure`, `bloom`, `stars`, `cloud` | 01-core `PRESETS` |
| `bloom` | Multiplies every preset's bloom | 01-core |
| `timeOfDay` | Default time: `auto` (viewer's clock), `day`, `sunset`, `night` | 01-core |
| `tilt` | Miniature lens on by default | 01-core |
| `telegramBot` | Bot username for Approve/Skip without a relay | 07-diablo |

### LAYOUT

| Knob | Meaning |
| - | - |
| `islands[]` | Department islands, in order: `{ id, name, agents: [keys, lead first], hue, a, r }`. `a` is degrees round the tower (0 = toward the opening camera, + to its right), `r` the distance (default `ringR`). Each becomes a full island with desks, homes, road, tower; its Orbits are the agents listed (missing ones are skipped). |
| `fallbackIsland` | Island id for agents the layout doesn't list |
| `ringR` | Default distance of the islands; the monorail runs inside it |
| `companies[]` | Still islands: `{ id, name, note, hue, a, r, scale, empty }`. `empty: true` is a marked-out plot with a signpost; otherwise a building behind scaffolding with a "Coming soon" banner |
| `hallScale` | Diablo Tower's island size |
| `tower` | `{ baseFloors, followersPerFloor, maxExtra }`: floors = base + followers / perFloor (at most maxExtra more) |
| `camera` | `introFrom`, `introTo` (fly-in), `overview` (distance factor), `elev` (overview angle, radians), `portrait`, `portraitElev` (upright phones), `targetY` |

Island ids `content`, `money`, `growth`, `ops` get their own label line (next post, ₹ this month, followers,
health) in `hqIslandInfo` (07-diablo.js); `content` also gets the floating cards of today's posts. Keep those ids
if you move the islands.

### AGENT_LOOK

`{ key: { accent: '#hex', prop, title, ink } }` per agent: scarf/wing-tip/visor-rim colour, the prop held at
work (`coins, calculator, box, megaphone, newsletter, plane, glass, trophy, camera, medkit, flask, briefcase,
clipboard`), a short title for labels, and `ink: true` for the dark Diablo body (with crown).

### decorate(api)

Called once after the world is built. `api` has `THREE, scene, LAYOUT, THEME, hall, city, makeIslandBase,
makeTree, makeLamp, stdMat, glowMat, canvasTex, signTex, mergeStatic, CSS2DObject, clockT`. Add meshes to
`scene` (bake still ones with `mergeStatic(group)`); for animation, keep a reference and update it from a
`setInterval`, or patch a frame hook in your own copy.

## Where things are (when a variant needs more than knobs)

| File | What | Change it for |
| - | - | - |
| `src/00-config.js` | THEME, LAYOUT, AGENT_LOOK defaults, `hqSafe()` | new knobs |
| `src/01-core.js` | Renderer, camera, post (bloom, tilt, grade), sky, time of day | a different look pipeline |
| `src/02-world.js` | Materials, particles, clouds, island bases, **Diablo Tower** (`buildHall`, `setTowerFloors`) | the tower or the cloud sea |
| `src/03a-blocks.js`, `03-district.js` | What stands on an island (roads, homes, desks, buildings, gate, billboard); `slotPosition` reads LAYOUT | a different island interior |
| `src/03b-transit.js` | Monorail, hover cars, blimp | traffic |
| `src/04-robot.js` | **Orbit** geometry (`botGeo`), face (`drawFace`), props (`makeHqProp`), envelope, walking, moods, courier (`startCourier`) | the mascot |
| `src/05-city.js` | Docs -> islands (`applyDocs`, `normDoc`), camera, reel director, picking, labels | camera moves |
| `src/06-ui.js` + `page.html` | Console (Agents, Messages, Settings), top numbers, Needs-you cards, Reel overlay, keys, main loop | the UI |
| `src/07-diablo.js` | **Data adapter** (demo, GitHub, `?data=`), island docs, approvals and `window.diabloDecide`, bus messages, celebrations, big numbers, company islands, content cards, Connect dialog, boot | data behaviour |
| `src/05b-detail.js` | Skyborne's session detail helpers (kept for `isBusy` and formatting; its panels are unused) | nothing |

## Data and page switches

- Data: embedded demo by default; Connect saves a read-only GitHub token (`localStorage` `hq_token`, `hq_mode`,
  same API call as the old HQ page: `data/office.json` of `letagentswork/diablo`); `?data=<url>` wins. Refresh 60 s.
  Read fields: `company.{followers, goal.target, revenue_month_inr, approvals_pending, health, ai_usage?, reels_posted?,
  approvals_done?, telegram_bot?}`, `agents[].{key, name, role, status, built, task, goals, approvals, messages,
  counts, commands}`, `links[]`, `calendar[]`, `posts[]`, `generated_at`. Optional fields show "—" when missing.
- Approve / Skip call `window.diabloDecide(id, approve)`: with `window.DIABLO_RELAY` set it POSTs `{id, approve}` to
  `${DIABLO_RELAY}/decide`; otherwise it opens `https://t.me/<bot>` (`window.DIABLO_TELEGRAM_BOT`,
  `company.telegram_bot` or `THEME.telegramBot`) or says "Approve in Telegram". In the demo it just simulates.
- URL: `?data=`, `?time=day|sunset|night`, `?safe=1`, `?console=0|1`, `?nointro`, `?shots` (keeps full resolution
  for screenshots), `#demo`.
- Keys: R reel, N big numbers, S safe to film, C console, T time, M sound, F full screen, A/D approve/skip.

## Licence

Apache-2.0 (LICENSE). Keep NOTICE with every build (build.js copies LICENSE, NOTICE and the font/three.js licences
into the output) and keep the "Based on Skyborne (Apache-2.0)" line in the About popover. Don't use the Skyborne
name or the Skybot logo. Skyborne's original page notes are in `upstream/CLAUDE.skyborne.md` (its rules about the
Skyborne name and its local server no longer apply here).
