# Tempest HQ world

A 3D world for the owner's companies: the Founder's Palace in the middle, one floating island per company with
its CEO robot, its goal banner and progress, and Diablo (the butler) carrying approvals across the bridges.
Fork of Skyborne (Apache-2.0); see `source/LICENSE` and `source/NOTICE`. Robots are original designs.

- `built/` — ready to open: `built/index.html` (add `?shots&nointro&time=day|sunset|night` for still pictures).
- `source/` — the builder (three.js). `cd source && npm install && node build.js tempest`.
  Themes/layouts live in `source/variants/<name>.js`; window API `window.__hq` (selectBot, selectDistrict,
  overview, setNums, setTime, simulate …). Notes: `built/NOTES.md`. Design spec: `SPEC.md`.
- Live data: Diablo writes `data/office.json` (`diablo/hq.py`); connecting the world to it is the next step.
