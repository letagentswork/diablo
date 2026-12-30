# Build Your Late-Night AI Booking Agent
*Capture every table reservation after hours without paying a night receptionist.*

## What You Need
* **Vapi.ai or Retell AI (Voice API):** Handles the phone call logic. Free tier includes initial testing minutes. After that, roughly $0.05 to $0.10 per minute. No monthly subscription.
* **OpenAI API (GPT-4o mini):** Powers the conversation brain. Pennies per conversation (requires a small $5 API credit deposit).
* **Make.com:** Connects the AI call to your scheduling tool. Free tier covers up to 1,000 operations per month.
* **Google Calendar:** Holds the table reservations. Free.

---

## Step-by-Step Build Guide

### Step 1: Write Your System Prompt
1. Go to your OpenAI account or your voice provider's prompt builder.
2. Paste this exact prompt, replacing the bracketed text with your details:
   > "You are a friendly, helpful phone receptionist for [Restaurant Name]. Your only job is to book table reservations for late-night callers. Ask for and collect these three things one at a time: 1. Party size, 2. Date and time, 3. Caller's name and phone number. Once you have all three, confirm the details back to the caller. Keep every response under two sentences so it sounds natural on the phone."

### Step 2: Set Up the Voice Agent (Vapi.ai)
1. Create a free account at [vapi.ai](https://vapi.ai).
2. Go to **Assistants** and click **Create Assistant**.
3. Select a fast voice model (like OpenAI's GPT-4o mini for the brain and 11Labs or Play.ht for the voice).
4. Paste the system prompt from Step 1 into the Assistant's prompt field.
5. Save your assistant.

### Step 3: Connect Your Calendar (Make.com)
1. Create a free account at [Make.com](https://www.make.com).
2. Create a new scenario with a **Webhooks** module set to "Custom Webhook".
3. Copy the webhook URL and paste it into your Vapi assistant settings as an end-of-call report webhook.
4. Add a **Google Calendar** module to your Make.com scenario and select **Create an Event**.
5. Map the variables from the Vapi call transcript (Name, Party Size, Time) into the Google Calendar event fields.

### Step 4: Get Your Phone Number
1. Inside Vapi, go to the **Phone Numbers** tab.
2. Buy a virtual phone number (typically $1 to $2/month).
3. Assign your AI Assistant to that number.
4. Forward your restaurant phone to this number after closing time, or give customers the direct number for late-night bookings.

---

## Common Mistakes & Fixes

* **Mistake:** The AI talks too much and bores the caller.
* **Fix:** Update your system prompt to include: *"Never speak for more than 15 seconds at a time. Ask a question and wait for the response."*

* **Mistake:** The AI books tables when you are fully booked.
* **Fix:** Instead of a static prompt, connect Make.com to check your Google Calendar availability *before* the AI confirms the time. (Check Make.com's "Search Events" module documentation for setup).

---

## Next Step
Want more practical agent builds that save time and money? Follow **@letagentswork** for weekly blueprints.