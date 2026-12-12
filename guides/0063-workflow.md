# The 24/7 Booking Assistant
Stop losing midnight guests to delayed replies and secure reservations while you sleep.

## What You Need
*   **Make.com Account:** Connects your tools. (Free tier includes 1,000 operations per month).
*   **OpenAI Account:** Powers the AI responses. (Pay-as-you-go; expect to spend less than $5/month for moderate traffic).
*   **Property Management Software (PMS):** Where your listings and calendar live (e.g., Hospitable, Guesty, or a connected Google Sheet for testing). *Check your specific PMS documentation for webhook or API access.*

## Step-by-Step Setup Guide

### Step 1: Capture the Incoming Inquiry
1. Log into Make.com and create a new scenario.
2. Add a **Webhook** module (Custom Webhook) as your trigger.
3. Copy the webhook URL and paste it into your PMS or inquiry form's notification settings so new messages ping Make.com instantly.

### Step 2: Process the Question with AI
1. Add an **OpenAI (Create a Completion)** module next.
2. Connect your OpenAI API key.
3. Select model `gpt-4o-mini` for speed and low cost.
4. Copy and paste this exact system prompt:
   > "You are a polite, helpful concierge for [Insert Property Name]. Answer the guest's question using only these details: [Insert Property FAQs and Rules]. Keep replies under 3 sentences. If the guest asks to book, provide this direct link: [Insert Booking Link]. If you do not know the answer, reply: 'Let me have our team check on that and get right back to you.'"

### Step 3: Send the Response
1. Add your messaging module (Gmail, Twilio for SMS, or your PMS integration).
2. Map the output from the OpenAI module into the message body field.
3. Turn your Make.com scenario **ON**. 

## Common Mistakes and Fixes
*   **Mistake:** The AI invents fake amenities or discounts. 
    *   **Fix:** Tighten your system prompt. Add the phrase: "Do not guess. If the answer is not in the provided details, use the fallback response."
*   **Mistake:** Scenario stops working after a few days. 
    *   **Fix:** Check your OpenAI billing balance. Pay-as-you-go accounts require an active credit card on file.

---

Want more practical automations that save you hours? Follow **@letagentswork**.