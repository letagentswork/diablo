# Tempest · Diablo HQ

The owner's sky-kingdom of agent-run companies, built on the Diablo HQ world (a fork of Skyborne, Apache-2.0: NOTICE,
LICENSE and the About credit are kept; the Skyborne name and logo are not used). Everything in the look is original:
generic fantasy pieces (arched gates, little castle towers, flags, banners, lanterns, a palace) and our Orbit owl-robot.
No anime characters, designs, logos or settings are reproduced.

Source: `../base-tempest` (variant `variants/tempest.js` + engine changes in `src/`). Build:
`cd base-tempest && node build.js tempest --out ../tempest`. Pictures: `node tools/gallery.js ../tempest ../tempest_gallery`
then `python3 tools/sheets.py ../tempest_gallery`.

## The world
- **Founder's Palace · You** (middle, replaces Diablo Tower): white palace with mint roofs, four turrets, a keep, and a
  throne room at the top (open colonnade, golden throne, mint dome). Above it the founder's emblem (gold crown + mint star)
  turns slowly; the star pulses amber while approvals wait. Promenade, lanterns, gardens. Diablo's writing desk is in front.
- **Sol Ventures** (biggest: outer ring with a castle wall and towers, 8-floor CEO tower, sun mosaic, sun banners).
  CEO Veldora at a walnut-and-gold executive desk. Goal banner "10 clients or die" 3/10. Bridges to two satellites:
  **Offdefault** (small island, Testarossa's desk, her approvals) and **Social House** (small office).
- **Let Agents Work**: CEO Benimaru at a black-and-red command desk with a glowing campaign map; the 11 team agents sit at
  desks in three pods (agents not built yet sleep at their desks). Goal "1,000 followers or die" from office.json followers.
- **SnoutSync**: CEO Milim; dog-park lawn with paw prints, three kennels, hurdles, a hydrant, paw signs. "1,000 users or die" 120/1,000.
- **StayEdge** (dimmed, setting up): CEO Shuna at a clean modern desk; scaffolding, crane, crates, a SETTING UP sign.
  "First 10 customers or die" 0/10.
- **Your next company**: empty plot, "CEO TO BE CHOSEN" sign.
- Every company island: CEO tower with battlements, turrets and flags, a goal tapestry (goal + progress bar) hanging
  down its front, an arched gate with towers, rim towers, lanterns. Arched wooden bridges with rope rails and lanterns
  join the palace to each island (the old monorail still runs under them).
- Labels: island name, CEO, goal with a progress bar (phones show name + CEO only; the console has the goals).

## The CEOs (src/04-robot.js `HQ_OUTFITS`, `HQ_PERSONAS`)
- **Diablo** (butler/PA): black tailcoat with tails, white collar and bow tie, white gloves, silver monocle ring, silver
  buttons, silver tray with glowing cards. Calm; bows when an approval is decided and on arrival. Walks the bridges to a
  CEO with his tray every ~40-65 s (islands with waiting approvals first) and walks back (`Robot.startTrek`, route in
  `trekRoute`).
- **Veldora**: white and gold, golden sun crown with rays, long gold-and-white cape, sun on the chest, trophy. Loud: big
  speech bubbles, wide arm gestures, laughs (bounces) on wins.
- **Milim**: pink/lilac/yellow, yellow bandana, paw-print badge, ball. Hops and spins with confetti.
- **Benimaru**: dark red-and-black jacket, gold epaulettes with fringe, gold buttons, baton with a small flag. Steady, points.
- **Shuna**: white with a soft lavender coat, gold brooch, small tablet. Calm.
- Team agents keep their Orbit looks. CEOs talk in speech bubbles with short lines of their own (lines in `AGENT_LOOK.*.lines`,
  `{cur}`, `{target}`, `{n}` filled in).

## Data
- Demo works as before. Connected (GitHub token or `?data=`): office.json feeds Let Agents Work (agents, followers) and
  Diablo's approvals. CEOs are added to the data if office.json doesn't list them.
- `COMPANIES` in the variant: per company `goal`, `current`, `target`, `unit`, and `url` (a JSON `{ current, target }`,
  read every minute) so real numbers can plug in per company; `metric: 'followers'` reads office.json.
- Console: one card per island (CEO, goal bar, its Orbits), then "More of Tempest" (Social House, next company).

## Engine changes (base-tempest/src)
00/05: outfit fields pass through `normDoc`; overview can target off-centre (`camera.targetX/Z`). 02: `LAYOUT.noHall`
hides Diablo Tower. 03: per-island desks, scale, fixed floors, `style: 'palace'`, `dim`, `seatAll`, extra walk shapes,
`islandBuild`/`roofBuild`/`desk` hooks, kingdom labels, walk-map flood fix. 04: palettes, outfits, props (tray, ball,
baton, tablet), personality moments (bow, gesture, laugh, hop, spin, point, tablet), trek mode, speech bubbles.
06: company goal bars in the console. 07: COMPANIES, CEO injection, errands, bow on approvals, CEO cheers in the demo.

## Pictures (../tempest_gallery)
1_world_morning_dusk_night.jpg, 2_islands_up_close.jpg (with Diablo on a bridge and the console),
3_characters_ceos_and_team.jpg, 4_console_phone_reel.jpg, plus the single PNGs.

## Known limits
- The gallery runs in software WebGL; `simulate()` doesn't age particles, so the gallery clears them before each shot.
- Team close-ups at the pods are a little crowded (neighbouring Orbits in frame).
- Diablo's bridge walk is straight lines; other bots don't step aside for him on islands.
