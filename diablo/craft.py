"""Craft rules distilled from the installed skills (virality, hook-mining, humanizer),
so every Diablo prompt follows them. Edit here to change them everywhere."""

# From .claude/skills/virality: the 8-point hook checklist and the 5 rotating angles.
HOOK_CHECKLIST = """Every hook must pass all eight:
1. Frame 0 is already moving: no fade-in, black or empty frame.
2. Frame 0 shows something the viewer instantly recognises (the app, the platform logo, their problem), not abstract art.
3. The biggest element owns at least 40% of the frame and moves from frame 1.
4. Something extraordinary happens before 3 seconds: it builds itself, breaks, a number races and locks.
5. The claim lands around 1.2-1.6 seconds, word by word, big and high contrast.
6. The first spoken word is within 0.5 seconds and is the subject, not filler.
7. It works on mute.
8. It is about the viewer's own account, business or time, not about us or AI in general."""

HOOK_ANGLES = ["result_first", "self_proving", "contrarian", "pain_first", "something_breaks"]

# From .claude/skills/hook-mining: keep the proven skeleton, swap only the power words.
HOOK_REMIX_RULES = """Remix rules (keep the psychology, swap the power words):
- Hold fixed: the pattern, clause order, specificity (a number stays a number), rhythm, where the tension resolves, point of view.
- Swap only the charged words: the verb, the intensifier, the noun carrying the emotion.
- Never copy a hook verbatim and never invent a statistic. Any number must be true for us.
- Keep the curiosity gap open: the payoff belongs after the hook."""

# From .claude/skills/humanizer: the tells that most often make a script read as AI.
HUMANIZER_RULES = """Remove AI writing tells without changing any fact, number, name or claim:
- "Not X, but Y" contrasts and staged run-ups before the point.
- One-line dramatic closers and deep-sounding sayings.
- Forced groups of three, repeated sentence openings, stacked qualifiers.
- Dashes as the universal connector (use full stops or commas).
- Stock AI words (delve, unleash, game-changer, seamless, supercharge, elevate, unlock, robust, leverage).
- Inflated significance and sales language; passive voice with missing subjects.
Vary sentence length. Say each point plainly, the way a person talks."""

# From the reel lab (Kallaway-style retention, owner-approved builds 70451/70452): keep them watching to the end.
RETENTION_RULES = """Keep them watching after the hook:
- Story arc: hook (the promise) -> stakes (why it matters to them) -> the turn (the surprising part) -> payoff
  (deliver exactly what the hook promised) -> one clear call to action. No section without a job.
- Re-hook every 7-10 seconds: a new question, a number, a "but here's the catch", or a visible change on screen.
- Open a loop before closing the previous one (tease step 3 while showing step 2); close every loop by the end.
- Cut anything that doesn't move the viewer toward the payoff; the payoff comes before the CTA, never after."""

