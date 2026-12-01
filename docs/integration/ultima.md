# Ultima: digital products (feature 3)

Module: `diablo/money/ultima.py`, store adapters in `diablo/money/stores/` (`gumroad.py`, `payhip.py`, `razorpay.py`).
Tests: `tests/test_ultima.py` (offline; LLM, Chrome, GitHub and store HTTP mocked).

Ultima takes the best-performing free guides and bundles them into paid kits. It lists the kits on every store
it can reach and records each sale in the shared ledger (`revenue`, agent `ultima`). Ultima never moves money:
each store pays out to the business account the owner sets in that store's dashboard.

## Store research (checked 30 Nov 2026 against official docs/pages)

| Store | API can create product + file? | API can read sales? | Fees | India payout / UPI | First set? |
|---|---|---|---|---|---|
| **Gumroad** | **Yes**: `POST /v2/products`, file upload via `/v2/files/presign` → S3 parts → `/v2/files/complete`, `files[][url]`, `/covers` | Yes: `GET /v2/sales?after=&page_key=` (has `utm_*`, `referrer`) | 10% + $0.50 per direct sale (30% via Discover) | Bank payout in INR (Tuesdays, $100 min, 7-day hold); PayPal Connect excludes India; buyers in India see UPI | **Yes: primary, fully automatic** |
| **Payhip** | No: public API = coupons + license keys only | Webhooks only (paid/refunded); a scheduled Actions run can't receive them | 5% on the free plan + Stripe/PayPal fees | PayPal works for India | **Yes: manual listing** (lower fee, second storefront) |
| **Razorpay** (Payment Pages) | No create-page endpoint in the public API reference (Payment *Links* are per-customer, not a storefront) | Yes: `GET /v1/payments?from=&count=&skip=` (paise, `notes`) | ~2% domestic incl. UPI, ~3% international, + 18% GST on the fee | Native INR settlement to the business bank; UPI | **Yes: the India/UPI option** (manual page, automatic sales) |
| Lemon Squeezy | (read-only products) | Orders API | 5% + 50¢ | n/a | **No**: stopped new sign-ups on 16 Nov 2026 and stops processing on 31 Mar 2027 (docs.lemonsqueezy.com/migration) |
| Topmate | No public API | No | 10% direct (20% marketplace) | UPI, INR | Later, manual only |
| Etsy (digital) | Open API v3 can, but needs an approved app and Commercial Access for full use | Yes (receipts) | listing fee + ~6.5% + processing | Yes | Later (needs app review) |
| Whop | Has a products/variants API (2026) | Yes | platform % | Varies | Later: audience mismatch, worth a look for a membership tier |
| Ko-fi / Stan Store | No product API (Ko-fi: webhooks only; Stan: none) | Ko-fi webhook only | 0–5% | PayPal/Stripe | No |

**Why this set:** Gumroad is the only store where software does the whole job (create, upload, cover, publish,
sales with UTM attribution), and it now pays Indian bank accounts in INR. Payhip adds a cheaper second storefront
(5%), but the lead has to list on it in the browser. Razorpay gives Indian buyers a ₹ price and UPI with
low fees and INR settlement, and its sales can be read by API. Lemon Squeezy is ruled out because it is shutting down.

## Public functions (Diablo / lead)

- `tick() -> list[str]`: call every 2-hour check. It does three things:
  - `sync_sales()`: one API call per configured store, so it's cheap.
  - Weekly (kv `ultima.last_pick`): `pick_next_product()`, then `build_product()`, then `queue_launch()`. That's 2 LLM calls plus a Chrome print.
  - Monthly (kv `ultima.last_retire`): `retire_flops()`.
- `morning() -> str` returns a line like `"Ultima: 1 kit ready to launch · 3 sales ($36) this week · 2 manual listings to do"`
  or `"... waiting for store keys (GUMROAD_TOKEN, RAZORPAY_KEY_ID, ...)"`.
- `sheet_tab()` returns `("Products", header, rows)`. `health()` returns checks for each store, overdue manual listings, and Chrome for PDFs.
- `pick_next_product(force=False) -> int | None` scores posted reels with guides: 3×saves + 3×shares + comments
  + ₹/10 from `senna.per_reel()` (falls back to the ledger). It skips reels younger than 3 days and guides already in a starter.
  One `llm.ask_json` call groups 2–4 related guides into a "<Topic> Agent Starter Kit" priced $9–19.
  Bigger tiers: once 3 or more starters are live and not yet packed, it makes a **pack** ($29–49). Once 2 or more packs exist, it makes a **bundle** ($49–99).
  At most one pack or bundle every 28 days.
- `build_product(pid) -> dict` writes everything to `data/products/<slug>/`:
  - `<slug>.pdf`: the guides as chapters, printed through `guide_pdf.pdf_html` + `_print` with the same brand template.
    If Chrome is missing it falls back to `guide.md`.
  - `prompts.md`: code blocks and quoted prompts pulled out of the guides.
  - `<slug>.zip`: the buyer download (PDF + prompts + README).
  - `cover-1280x720.png` and `cover-1080x1080.png`: PIL, brand colours and fonts.
  - `copy.md`: description, benefit bullets and FAQ, from one `ask_json` call with a template fallback.

  Status changes to `built`.
- `queue_launch(pid)` queues the approval action `ultima.launch` with title `Launch '<title>' at $12 / ₹999`,
  detail = copy + contents, payload `{pid}`. Status changes to `awaiting_approval`.
- `launch(payload)` (registered as **`ultima.launch`**) runs on approve:
  1. Uploads the cover to `shop/<slug>/cover.png` on the guides site.
  2. Each store in `ultima.stores` that `AUTO_CREATE` and `configured()` gets `create_product` and returns its URL.
  3. Every other store gets a **`listing_tasks`** row starting "manual upload needed: …", with click-by-click steps and local file paths.
  4. Status changes to `listed` if any URL exists, otherwise `approved`.
  5. Rewrites `/shop/`.
- `listing_tasks(open_only=True) -> list[dict]` lists the lead's browser to-do items. When one is done, call `complete_listing(task_id, url)`.
  That saves the URL, marks the product `listed` and refreshes `/shop/`.
- `cta_for_reel(reel_id) -> dict | None` returns `{product_id, title, price_usd, price_inr, url, text}`, where text is "Want the full kit? → …".
  The URL carries `utm_campaign=reel-<id>`, so Gumroad sales are credited to that reel. The lead adds it to guide pages and DMs.
- `publish_shop() -> str | None` writes `shop/index.html` (via `guides._render` / `_gh_put`, Pages provider only).
  It lists every listed product with a cover and a buy button for each store.
- `sync_sales() -> list[str]` records `ledger.record_revenue(agent="ultima", source=<store>, kind="sale"|"refund", ...)`.
  The `ref` is the order id, with `<id>:refund` for refunds. `reel_id` comes from UTM or the guide-page referrer, or from the product's single reel.
  It also updates `products.sales` and keeps a cursor per store in kv. Duplicates are ignored through the ledger's `UNIQUE(source, ref)`.
- `record_manual_sale(store, order_id, amount, currency, pid=None, reel_id=None, refund=False)` is for Payhip sales,
  entered from the store's email or dashboard.
- `retire_flops(force=False)` runs monthly. Listed products with 0 sales after 45 days get the approval action **`ultima.retire`**.
  On approve, Gumroad is disabled by API, the other stores get "unpublish" listing tasks, and the product drops off `/shop/`.
- `launch_content(pid) -> list[str]` returns three briefs: launch reel, carousel and story sequence. The lead adds them to the calendar.

Tables: `products` (fields as specified, plus `outline_json` and `listed_at`) and
`listing_tasks(id, product_id, store, task, status, url, created_at, done_at)`. Both are created by `ensure_tables`.

## Env vars / secrets

| Name | Needed for |
|---|---|
| `GUMROAD_TOKEN` | Gumroad OAuth access token, scopes `edit_products view_sales` |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Razorpay live API keys (read payments) |
| `PAYHIP_STORE_URL` (optional) | Marks Payhip as set up (no API key exists) |

Each one is read with `env(..., required=False)`. Without it, the store gets manual tasks and health is amber.
The cover and `/shop/` page reuse `GH_GUIDES_TOKEN` and `guides.pages_repo`.

## settings.yaml (lead adds; all optional, defaults shown)

```yaml
ultima:
  stores: [gumroad, payhip, razorpay]   # order = buy-button order
  fx_inr: 83              # $12 -> ₹999 (rounded to x49/x99)
  starter_usd: 12
  flop_days: 45
  pick_every_days: 7
  retire_every_days: 30
  min_reel_age_days: 3
  payhip: {store_url: ""}
```

Dependencies: none new (`requests`, Pillow; PDF uses the Remotion headless Chrome like `guide_pdf`).

## Known limits

- Gumroad file upload follows the documented presign → parts → complete flow. Part size is file size ÷ number of parts,
  which is one part for kits under S3's limits. This was tested with mocks only, because the container can't reach api.gumroad.com.
  The Gumroad sale→product match uses `custom_permalink`/`permalink`/`product_name`, and the product title must stay unchanged on Gumroad.
- Payhip has no product or sales API, so listings and sales are manual (`record_manual_sale`). Revenue is undercounted there until then.
- Razorpay payments are matched by the page's `product` note or its title. Leave both as set in the task.
  UTM/reel attribution for Razorpay only works if the page passes a `utm_campaign` note.
- Etsy, Whop and Topmate aren't built. Each one is a new ~60-line adapter in `stores/` plus a line in `stores/__init__.py`.

## Owner checklist

1. **Gumroad** (sell globally, automatic):
   1. Sign up at gumroad.com with the business email.
   2. Go to Settings → Payments and add the Indian business bank account (INR). Complete the tax info.
   3. Go to Settings → Advanced → Applications → "Create application". Use any name, e.g. "Diablo", and redirect URI `http://localhost`.
   4. On the application, click **"Generate access token"**.
   5. Save it as GitHub secret `GUMROAD_TOKEN`, and in `.env` on your PC.
2. **Razorpay** (Indian buyers, UPI):
   1. Sign up at dashboard.razorpay.com as the business. Finish KYC (business PAN, bank account, website = the guides site).
   2. Go to Account & Settings → API Keys → **Generate Live Key**.
   3. Save both values as GitHub secrets `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`.
   4. The lead creates one Payment Page per kit from the listing task.
3. **Payhip** (optional second storefront):
   1. Sign up at payhip.com on the Free plan.
   2. Go to Settings → Payouts and connect PayPal (business).
   3. Send the store URL to the lead, who sets `ultima.payhip.store_url`. Listings happen in the browser.
4. Approve the "Launch '…'" item in the daily digest. Ultima lists the kit on Gumroad itself.
   The lead does the Payhip and Razorpay listings from `listing_tasks()`.
