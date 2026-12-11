# The Offdefault Lead-Capture Workflow
Stop manual replies and let a basic AI agent handle your inbound leads in the background.

## What You Need
*   **Google Sheets:** Free (for storing incoming leads).
*   **Make.com Account:** Free tier available (gives you 1,000 free operations per month).
*   **OpenAI API Key:** Paid (pay-as-you-go, load $5 to start).

---

## Step-by-Step Setup Guide

### Step 1: Create Your Lead Tracker
1. Open Google Sheets and create a new blank spreadsheet named "Inbound Leads".
2. Set up three column headers in Row 1: 
   * Column A: `Name`
   * Column B: `Email`
   * Column C: `Message`
3. Add one test row of data so your automation has something to read later.

### Step 2: Connect Make.com to Your Sheet
1. Log into your Make.com account and click **Create a new scenario**.
2. Add a **Google Sheets** module and select the action **Watch Rows**.
3. Connect your Google account, select your "Inbound Leads" spreadsheet, and set the limit to `1`.
4. Run a quick test to make sure Make.com can read your test row.

### Step 3: Add the AI Processing Step
1. Click the plus icon to add the next module and search for **OpenAI**.
2. Select the action **Create a Completion** (or **Create a Chat Completion**).
3. Connect your OpenAI API key.
4. Copy and paste this exact prompt into the user message field:
   > "Draft a short, polite, and professional reply to this potential client: {{3.Message}}. Acknowledge their inquiry and let them know we will follow up within 24 hours."
   *(Note: `{{3.Message}}` links directly to the message column from your Google Sheet module).*

### Step 4: Route the AI Output
1. Add a final module (such as Gmail or Slack) to send the AI-generated draft to yourself or directly to the client.
2. Map the output from the OpenAI module into the body of your email or notification message.
3. Turn your Make.com scenario **ON**. 

---

## Common Mistakes & Fixes
*   **Error: Make.com fails to trigger instantly.**
   * *Fix:* On the free tier, Make.com checks for new rows every 15 minutes. For instant triggers, upgrade to a paid Make plan or use a webhook trigger instead of polling.
*   **Error: OpenAI module returns an "Insufficient Quota" error.**
   * *Fix:* Your OpenAI account is out of funds. Add a minimum of $5 to your OpenAI billing settings and ensure your API key is active.

---

Want us to build custom multi-step agents directly into your software stack? Follow **@letagentswork** for more practical automation teardowns.