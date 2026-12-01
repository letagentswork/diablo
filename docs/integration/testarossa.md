# Testarossa: Offdefault growth agent

Module: `diablo/money/testarossa.py` (+ `diablo/money/gmail.py`, shared Gmail sender). Tests: `tests/test_testarossa.py`.
Grows Offdefault (the owner's app & AI-agents studio) from the Let Agents Work audience.
Feature 1: promote Offdefault (DM button, bio link, guide footer, free audit page, lead replies, follow-ups, case-study reels).
Feature 2: sell "Diablo itself" (the `/ai-content-team/` service page + a monthly reel topic).

## Public functions

| Function | Returns | Use |
|---|---|---|
| `NAME`, `ROLE` | str | contract |
| `tick() -> list[str]` | status lines | every 2-hour check. One Sheets GET per tick; ≤5 LLM calls only when new audit responses exist. Once a day: follow-ups + page checks. |
| `morning() -> str` | e.g. `Testarossa: 1 new lead, 2 awaiting reply, 1 call booked` | 06:00 IST message |
| `sheet_tab()` | `("Offdefault leads", header, rows)` | Diablo HQ sheet |
| `health() -> list[dict]` | checks pricing_url, booking_url, audit_form, service_account, guides_site, gmail | Valkyrie |
| `command(cmd, arg) -> str` | reply text | Telegram `/lead` (list open leads) · `/lead 3 call` · `/lead 3 won 1500` (won + value also records revenue `source=offdefault, kind=service`) |
| `set_stage(lead_id, stage, value=None) -> str` | reply line | stages: new, contacted, call, proposal, won, lost |
| `dm_button(reel_id) -> dict \| None` | `{"label": "Done-for-your-business", "url": pricing_url+utm_source=instagram&utm_medium=dm&utm_campaign=reel_<id>}` | 3rd button in ReplyKaro (manual) and in Diablo's own DMs. None until `pricing_url` is set. |
| `bio_link() -> str \| None` | pricing (or booking) URL with `utm_medium=bio` | Instagram bio / link page |
| `guide_footer_html(reel_id=None) -> str` | inline-styled "Built by Offdefault — want this agent for your business?" block (`utm_medium=guide&utm_campaign=guide_<id>`) | lead inserts into guides.py page body. `""` until a link exists. |
| `next_case_study_topic() -> str \| None` | reel brief from the next unused case study | planner/calendar topic; returns a topic at most every 14 days and **consumes** it (call only when you will use it) |
| `diablo_service_topic() -> str \| None` | "I run my Instagram with 8 AI agents — here's the team" brief | at most once per 30 days, consumes |
| `publish_service_page() -> str` | `waiting / queued / pending / live / refreshed` | also run from `tick()` daily |
| `publish_audit_page() -> str` | same | also run from `tick()` daily |
| `poll_audits() -> list[str]` | status lines | run from `tick()` |
| `gmail.send_gmail(to, subject, body, reply_to=None, thread_id=None) -> {"id","threadId"}` | | shared with Carrera; raises `GmailError` (`.scope_missing` on 403 scope errors) |

Registered approval actions (Diablo's digest runs them on Approve):
- `testarossa.send_reply` payload `{to, subject, body, lead_id[, nudge]}`: sends via Gmail; on success lead stage → `contacted`
  (threads follow-ups via the stored Gmail threadId). On error the approval is `failed` with the error appended.
- `testarossa.publish_service_page`, `testarossa.publish_audit_page` payload `{page, hash}`.

## Flow
1. Owner's Google Form → response Sheet. Each tick Testarossa reads it (service account), finds rows not yet in `leads`
   (`agent=testarossa, kind=offdefault, ref="<timestamp>|<email>"`), makes ONE `llm.ask_json` per new lead
   (score 1-10, agent to build, price range, subject, email body) and queues
   `Reply to <name> (<business>) — score 8/10`. Nothing is emailed until the owner approves.
2. Leads in `contacted` with no update for 4 days get ONE templated nudge (no LLM), also queued for approval.
3. Pages (GitHub Pages guides site, via `guides._render`/`_gh_put`): `/audit/` and `/ai-content-team/`. First publish and
   every copy change (settings edited) queue an approval. Once approved, the service page's live numbers (followers from
   `follower_history`, reels posted, guides published) refresh weekly without a new approval (same approved copy).
   Without the Pages site (`GH_GUIDES_TOKEN` + `guides.pages_repo`) pages report `waiting`.
4. With no `pricing_url`, `tick()` says `Testarossa: waiting for pricing_url (checklist)` once a day; morning line says so too.

**Why a Google Form**: free, no backend, no spam handling or rate limits to manage, and the response Sheet is readable
with the service account Diablo already has. FormSubmit/Formspree-style services have free-tier caps or need email
confirmation per form; Apps Script needs owner code deployment. The form is embedded in `/audit/` (`?embedded=true`)
with a fallback link.

## Settings (lead adds to `config/settings.yaml`; all optional, defaults shown)
```yaml
testarossa:
  pricing_url: ""          # Offdefault pricing page
  booking_url: ""          # free Calendly / Cal.com link
  offer_lines:             # bullets on /audit/ and in the LLM prompt
    - Custom AI agents that do real work inside your business
    - Apps and automations built, shipped and maintained for you
    - Fixed price per project, you own everything
  price_range: ""          # e.g. "$800 - $5,000"
  ideal_client: Small businesses and solo founders drowning in repetitive work
  case_studies: []         # [{title, problem, agent, result}]
  utm: {source: instagram, campaign_prefix: "reel_"}
  audit_form_url: ""       # https://docs.google.com/forms/d/e/.../viewform
  audit_sheet_id: ""       # id of the form's response Sheet
  audit_sheet_range: "A1:Z"  # first tab; use "'Form Responses 1'!A1:Z" if the sheet has other tabs first
  reply_to: ""             # optional Reply-To address
  sender_name: Offdefault  # email signature
```

## Secrets / scopes
- Reuses `GOOGLE_SA_JSON` (Sheets service account) and `YT_REFRESH_TOKEN`/`YT_CLIENT_ID`/`YT_CLIENT_SECRET`.
- **Lead must add** `"https://www.googleapis.com/auth/gmail.send"` to `SCOPES` in `diablo/publish/youtube_auth.py`
  (not my file), then the owner re-authorises (below). Until then sends fail and health shows `gmail` red after the first try.
- No new pip/npm dependencies.

## Owner checklist
1. **Pricing & booking**: put your Offdefault pricing page URL in `testarossa.pricing_url`; make a free Calendly or
   Cal.com 30-min event and put its link in `testarossa.booking_url`. Add `price_range` and any `case_studies`.
2. **Audit form (2 minutes)**: go to forms.google.com → Blank form → title "Free AI agent audit · Offdefault". Add:
   1. Your name (Short answer, required)
   2. Email (Short answer, required, Response validation → Text → Email)
   3. Business / company name (Short answer, required)
   4. Team size (Multiple choice: Just me / 2-5 / 6-20 / 21-100 / 100+)
   5. What eats your team's time? (Paragraph, required)
   6. Tools you use today (Paragraph)
   7. Budget range (Multiple choice: Under $500 / $500-2k / $2k-5k / $5k+ / Not sure yet)

   Keep the question wording (Testarossa matches columns by the words email, business, team, time, tool, budget, name).
3. Click **Responses → Link to Sheets → Create a new spreadsheet**. Open it, click **Share**, paste the service account email
   (`client_email` inside your GOOGLE_SA_JSON, ends in `iam.gserviceaccount.com`) as **Viewer**, untick "Notify".
   Copy the sheet id (between `/d/` and `/edit` in the URL) into `testarossa.audit_sheet_id`.
4. In the form click **Send → link icon**, copy the link (`.../viewform`) into `testarossa.audit_form_url`.
5. **Gmail sending**: after the lead adds the gmail.send scope, run `python youtube_auth.py` on your PC, sign in with the
   Gmail account you want to send from, tick all permissions, and paste the new refresh token into the `YT_REFRESH_TOKEN`
   GitHub secret. If the Google consent screen is in "Testing", your account must be a test user (it already is for YouTube).
6. **ReplyKaro**: in your all-posts rule add a 3rd button "Done-for-your-business" with the URL from Diablo
   (`dm_button`, use `utm_campaign=replykaro` if one link must serve all reels).
7. Approve the `/audit/` and `/ai-content-team/` pages when they appear in the daily digest.

## Known limits
- Gmail API: free; consumer Gmail sending is capped (~500 recipients/day), far above our volume. Emails go only after approval.
- Sheets API read quota (60 reads/min/user) is irrelevant at one read per 2 hours.
- The Google Form iframe needs third-party cookies for some sign-in features only; anonymous forms work embedded. A plain link is shown too.
- Lead scoring is an LLM judgement; the owner sees the draft before sending.
- `next_case_study_topic()` / `diablo_service_topic()` consume their slot when called, so call them from the planner only when a topic slot is open.
