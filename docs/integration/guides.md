# Guides as public web pages

Module: `diablo/publish/guides.py` (+ templates in `diablo/publish/guide_site/`). Tests: `tests/test_guides.py`.

Each reel's free guide (`guides/NNNN-keyword.md`, path in `reels.guide_path`) becomes a public page
whose link the engagement department DMs to people who comment the keyword.

## Why this approach ($0)

`letagentswork/diablo` is private, and GitHub Pages on a private repo needs a paid plan, so it can't host the guides.
Two free providers sit behind one interface:

| | Telegraph (default) | GitHub Pages site (upgrade) |
|---|---|---|
| Setup | none | 5 owner steps (below) |
| URL | `https://telegra.ph/Title-11-28` | `https://letagentswork.github.io/guides/0007-inbox/` |
| Look | Telegraph's plain layout, no branding | Let Agents Work brand: cream paper, pink, Space Grotesk / Instrument Serif / JetBrains Mono, header + "Follow @letagentswork" CTA |
| Index / link-in-bio | none | landing page listing all guides, newest first |

- **Telegraph**, checked 28 Nov 2026: the official API page (telegra.ph/api) is live and still documents
  `createAccount`, `createPage` and `editPage`. You don't need to sign up. Content can be up to **64 KB**
  of node JSON, and the title up to 256 characters. Allowed tags are `a, aside, b, blockquote, br, code, em, figcaption,
  figure, h3, h4, hr, i, iframe, img, li, ol, p, pre, s, strong, u, ul, video`, and the only allowed attributes are `href` and `src`.
  Telegraph is used as the zero-setup default. Caveats: we have no control over the design, Telegram
  can moderate or remove pages, telegra.ph is blocked in a few countries, and its image upload endpoint was shut in 2024
  (we use no images). The CI container could not reach api.telegra.ph, so the code was tested only with mocks.
- **GitHub Pages** is free for **public** repos on GitHub Free. Files are written with the GitHub
  Contents API, with no git clone and no extra workflow. This option is on automatically once **both** the `GH_GUIDES_TOKEN` env var
  and `guides.pages_repo` exist. After the upgrade, `publish_pending()` also moves the existing Telegraph
  guides to the branded site, and `url_for()` returns the new URLs from then on. Old Telegraph links keep working.

## Public functions

- `publish(reel_id: int) -> str` publishes or updates the reel's guide and returns its public URL.
  It's idempotent. Telegraph edits the same page (`editPage` with the stored path), and Pages overwrites the same file using its
  `sha`. If the content hasn't changed, nothing is committed. Hook-test variants that share a guide file reuse the same page.
  On failure it raises `guides.GuideError`.
- `url_for(reel_id: int) -> str | None` returns the URL to DM, or None if the guide isn't published yet.
- `publish_pending() -> list[dict]` publishes every reel that has a `guide_path` but no page on the active provider
  (rejected reels are skipped). It returns `[{"reel_id", "url"}]`, or `{"reel_id", "error"}` for a reel that failed, and never raises per reel.
- `link_in_bio_url() -> str | None` returns the Pages site root (e.g. `https://letagentswork.github.io/guides/`),
  or None while running on Telegraph.
- `provider() -> "telegraph" | "pages"`, `rebuild_index() -> str`, `ensure_tables(conn)`.
- CLI: `python -m diablo.publish.guides [reel_id]` publishes one reel, or all pending reels if no ID is given.

Storage: table `guide_pages(reel_id PK, keyword, provider, url, path, published_at, updated_at)`. The Telegraph
account token is created once and stored in `kv["telegraph_token"]`. Note: `kv` lives in the committed
sqlite database. That's acceptable because the repo is private, and the token can only edit these guide pages. If it ever leaks,
delete the kv row: a new account is created, and pages are republished as new pages.

## When Diablo calls it

1. **Right after `script.write(reel_id)`** in `daily()`, once the guide file exists, call
   `url = guides.publish(reel_id)`. Wrap it in `try/except guides.GuideError`, then log the error and carry on: a failed guide
   must not block the reel. Add `guide_url` to the Telegram review message so the owner can open
   the guide before tapping Approve.
2. **Before posting** in `hourly()`, just before `publish_reel`, run `guides.publish_pending()` as a retry
   for anything that failed earlier. Then the DM link exists the moment comments arrive.
3. **Hook-test variants** need nothing special: they share the parent's guide file and page.
4. Engagement department: `guides.url_for(reel_id)` gives the link to DM. If it's None, call `guides.publish(reel_id)`.
5. If `script.write` rewrites a guide (fact-check loop), call `publish(reel_id)` again. It updates the same page in place.
6. Once a week, or after the upgrade, Diablo can send `guides.link_in_bio_url()` to the owner on Telegram
   as a reminder to put it in the Instagram bio.

The GitHub Actions workflow already commits `data/diablo.db`, so `guide_pages` and the token persist between runs.

## Settings (add to `config/settings.yaml`)

```yaml
guides:
  provider: auto          # auto (Pages when configured, else Telegraph) | telegraph | pages
  pages_repo: ""          # e.g. letagentswork/guides  (leave empty until the owner does the upgrade)
  pages_branch: main
  pages_url: ""           # optional custom domain root, e.g. https://guides.letagentswork.com/
```
If the whole `guides:` block is missing, everything defaults to Telegraph.

## Env vars / GitHub secrets

- `GH_GUIDES_TOKEN` is optional and only needed for the upgrade. The workflow must pass it in, e.g.
  `GH_GUIDES_TOKEN: ${{ secrets.GH_GUIDES_TOKEN }}` in the job's `env:` (the lead owns the workflow file).

## Dependencies

None new. It uses `requests` plus the standard library. Google Fonts are loaded by the visitor's browser.

## Owner steps: upgrade to the branded GitHub Pages site (optional, about 5 minutes)

1. **Create the public repo.** Go to github.com, click **+** (top right), then **New repository**. Set Owner to
   `letagentswork` and Repository name to `guides`. Select **Public**, tick **Add a README file**, and click **Create repository**.
2. **Turn on Pages.** In the new repo, open **Settings**, then **Pages** (left sidebar). Under *Build and deployment*,
   set Source to **Deploy from a branch** and Branch to **main** / **/(root)**, then click **Save**. The site URL will be
   `https://letagentswork.github.io/guides/`.
3. **Create a fine-grained token.** Click your avatar, then **Settings**, **Developer settings** (bottom left), **Personal access tokens**,
   **Fine-grained tokens**, and **Generate new token**. Fill it in like this:
   - Token name: `diablo-guides`. Expiration: 1 year, or the maximum your account allows (set a reminder to renew it).
   - Resource owner: `letagentswork`.
   - Repository access: **Only select repositories**, then pick `letagentswork/guides` only.
   - Permissions, then Repository permissions, then **Contents: Read and write**. Leave everything else as No access
     (Metadata: Read-only is added automatically).
   - Click **Generate token** and copy it. You'll see it only once.
4. **Add the secret to Diablo.** Open the private repo `letagentswork/diablo` and go to **Settings**, **Secrets and variables**,
   **Actions**, then **New repository secret**. Set Name to `GH_GUIDES_TOKEN`, paste the token as the Secret, and click **Add secret**.
   Then set `guides.pages_repo: letagentswork/guides` in `config/settings.yaml`, or ask the lead to.
   On the next run, Diablo publishes every guide there, plus the index page.
5. **Set the Instagram bio link.** In the Instagram app, go to **Profile**, **Edit profile**, **Links**, **Add external link**. Set the URL to
   `https://letagentswork.github.io/guides/` and the title to `Free guides`, then tap **Done**.

To use a custom domain later, add it under repo **Settings**, then **Pages**, then **Custom domain**, and set `guides.pages_url`.

## Known limits

- Telegraph: content is limited to 64 KB. Longer guides are trimmed at a block boundary and get a "Guide shortened"
  note. No tables (rows become `a · b` lines), only h3/h4 headings, no styling, no analytics hooks. The
  service is free with no SLA, and the API returns errors like `FLOOD_WAIT_x` if it's hammered (we make about 1 call per reel).
- Pages: a new page appears about 1 minute after the commit, while GitHub builds the site. Pages limits: 1 GB per site,
  100 GB/month soft bandwidth, 10 builds/hour soft. Each publish makes up to 3 commits (page, index, and `.nojekyll` once),
  and unchanged files are skipped. The public repo exposes the guide text, which is meant to be public anyway.
- Fine-grained tokens expire. When it does, publishing fails with `GitHub PUT ...: HTTP 401`, so renew the token in step 3.
- The Markdown converter is deliberately small: it handles headings, paragraphs, bold/italic/strike, inline code,
  fenced code, nested ordered/unordered lists, blockquotes, links (http/https/mailto only), simple tables and
  horizontal rules. Raw HTML in the Markdown is shown as text, never rendered.
