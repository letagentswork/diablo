# The Automated Instagram Content Agent
Get 10 hours back every week without writing posts from scratch.

---

### What You Need

* **Make.com Account:** Free tier (gives you 1,000 operations per month).
* **Apify Account:** Free tier (provides free monthly credits to run web scrapers).
* **OpenAI API Account:** Paid, but extremely cheap. Add $5 to your balance to get started (costs fractions of a cent per run).
* **Google Sheets:** Free (to hold your content calendar for review).

---

### Step-by-Step Guide

#### Step 1: Create your workflow in Make.com
1. Log into your Make.com account and click **Create a new scenario**.
2. Add a **Schedule by Make** module as your trigger. Set it to run once a day at your preferred time.

#### Step 2: Scrape trending niche content
1. Add an **Apify** module to your scenario and choose the "Run Actor" action.
2. Select an Instagram scraper actor (like the Instagram Post Scraper).
3. Input a competitor's profile URL or a niche hashtag as the target.
4. Set the maximum number of posts to retrieve to 3 or 5 to save your scraping credits.

#### Step 3: Generate captions with OpenAI
1. Add the **OpenAI (Create a Completion)** module next.
2. Connect your OpenAI API key.
3. Select the `gpt-4o-mini` model for speed and low cost.
4. Paste this exact prompt into the Messages field:
   > **System:** You are an expert social media manager. Write an engaging, clear, and practical Instagram caption based on the following scraped post data. Match the tone of a confident builder. Include 3 relevant hashtags.
   > **User:** Here is the scraped content: [Insert Text from Apify module here]

#### Step 4: Save to your Content Calendar
1. Add a **Google Sheets (Add a Row)** module as the final step.
2. Connect your Google account and select a sheet with columns for: *Date*, *Status* (set default to "Needs Review"), *Draft Caption*, and *Source Link*.
3. Map the OpenAI output text into the *Draft Caption* column and the scraped URL into the *Source Link* column.

#### Step 5: Review and Publish
1. Open your Google Sheet once a day.
2. Read through the AI-generated drafts.
3. Make any quick tweaks, copy the text into Instagram or your scheduler, and hit publish.

---

### Common Mistakes and Fixes

* **Mistake:** OpenAI returns a "Quota Exceeded" error.
  * **Fix:** You haven't added funds to your OpenAI API account yet. Log into OpenAI, go to Billing, and add a small prepaid balance (e.g., $5). ChatGPT Plus subscriptions do not cover API usage; they are billed separately.
* **Mistake:** The Instagram scraper returns empty data.
  * **Fix:** Instagram frequently updates its security. Check your Apify actor settings to ensure you are using an updated, community-tested scraper that supports proxies.

---

### Next Step
Want to build more systems like this? Follow [@letagentswork](https://instagram.com) for practical automation guides every week.