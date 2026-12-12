# Autonomous AI Lead Generation Workflow
**Promise:** Build a free daily lead engine that finds, scores, and drafts custom outreach while you sleep.

---

## What You Need
*   **Apify:** Scrapes local business profiles. *(Free tier gives you $5/month in credits, which covers this workflow).*
*   **Make.com:** Connects your tools without code. *(Free tier gives you 1,000 operations per month).*
*   **Google Sheets:** Stores your qualified leads. *(100% Free).*
*   **Claude (Anthropic):** Scores leads and writes outreach. *(Free web tier or low-cost API credits; API usage for this scale costs pennies).*
*   **Total Monthly Cost:** $0 on free tiers.

---

## Step-by-Step Guide

### Step 1: Set Up Your Database
1. Open Google Sheets and create a new sheet named "Daily Leads".
2. Add these exact column headers in Row 1:
   * `Company Name`
   * `Website`
   * `Score`
   * `Outreach Draft`

### Step 2: Configure Your Scraper
1. Create a free account on [Apify](https://apify.com).
2. Go to the Store and select a scraper (like the Google Maps Scraper or a directory scraper).
3. Set your target search (e.g., "Digital marketing agencies in Austin").
4. Set the run schedule to trigger every morning at 7:00 AM.

### Step 3: Connect Make.com
1. Create a free account on [Make.com](https://www.make.com).
2. Create a new scenario.
3. Add the **Apify** module as your trigger ("Watch Actor Runs"). Connect it to your Apify scraper.
4. Add a **Google Sheets** module ("Add a Row") and connect your "Daily Leads" sheet.

### Step 4: Add Claude to the Chain
1. Between Apify and Google Sheets, add an **HTTP / Make a Request** module to connect to the Claude API (or use Make's native AI integrations if available on your plan).
2. Paste this exact prompt into the body, mapping the website data from your scraper:

```text
You are an expert sales researcher. Review the business website provided below. 

Website URL: [Map Website Field Here]
Business Name: [Map Title Field Here]

Task 1: Score this prospect from 1 to 10 based on how likely they need professional freelance services (10 being a high-value target).
Task 2: Write a short, personalized outreach message (under 100 words). Mention one specific thing you notice about their business from their digital presence. Never use hype.

Return your response in this exact format:
Score: [Number]
Message: [Your drafted message]
```

3. Map the output of the Claude module into the `Score` and `Outreach Draft` columns in your Google Sheet.

### Step 5: Test and Turn On
1. Run the Make.com scenario manually once to test.
2. Check your Google Sheet to confirm clean data lands in the right columns.
3. Turn the scenario switch to **ON**. 

---

## Common Mistakes and Fixes

*   **Mistake:** Your scraper pulls irrelevant businesses.
    *   *Fix:* Add negative keyword filters in Apify or narrow your geographic search radius.
*   **Mistake:** Make.com stops running due to operation limits.
    *   *Fix:* Cap your daily scraper run at 10 to 15 leads max to stay well within the 1,000 free monthly operations.
*   **Mistake:** Claude gives messy responses that break your sheet.
    *   *Fix:* Explicitly state "Return your response in this exact format" in your prompt, keeping headers standard.

---

## Next Step
Follow **@letagentswork** for more practical automation builds that save you time.