# Stop Spam Calls with AI
*Build a personal phone screener in 20 minutes that answers unknown numbers so you never lose focus again.*

## What You Need
*   **Twilio Account:** Used to buy your phone number and handle incoming calls. (Free trial includes credits; about $1/month afterward).
*   **n8n Account:** Used to build the automation logic visually. (n8n Cloud has a free trial, or self-host for free).
*   **OpenAI Account:** Powers the voice assistant's brain. (Pay-as-you-go, costs pennies per call).
*   **Total Cost:** Effectively free to test, under $5/month to run.

---

## Step-by-Step Guide

### 1. Grab a Twilio Phone Number
1. Log into your Twilio console.
2. Navigate to **Phone Numbers** > **Manage** > **Buy a number**.
3. Choose a number with Voice capabilities and buy it (use your free trial credit).

### 2. Set Up Your n8n Workflow
1. Log into n8n and create a new workflow.
2. Add a **Webhook** node as your trigger.
3. Set the HTTP Method to `POST` and copy the Production URL.

### 3. Connect Twilio to n8n
1. Go back to your Twilio console and click on your new phone number.
2. Scroll down to the **Voice Configuration** section.
3. Under "A Call Comes In", select **Webhook** and paste your n8n Webhook URL. Set the method to `POST`. Save your changes.

### 4. Add the AI Brain
1. In n8n, connect an **OpenAI** node to your Webhook node.
2. Select the `gpt-4o-mini` model for fast, cheap responses.
3. Copy and paste this exact prompt into the system message:
   ```text
   You are a polite, professional executive assistant. Greet the caller warmly, ask for their name, and ask for the specific purpose of their call. If it is a sales pitch, robocall, or spam, politely tell them the owner is unavailable and end the call. If it is a legitimate client or urgent matter, confirm their details and let them know you are passing the message along. Keep your responses short and conversational.
   ```

### 5. Route the Real Clients
1. Connect a **Twilio** node after the AI node.
2. Set the action to **Send SMS**.
3. Enter your real, personal phone number as the recipient.
4. Set the message body to output the AI's summary of the call.

---

## Common Mistakes & Fixes

*   **Mistake:** Twilio returns a 404 error when someone calls.
    *   **Fix:** Make sure your n8n workflow is switched to **Active** in the top right corner.
*   **Mistake:** The AI sounds robotic or takes too long to reply.
    *   **Fix:** Double-check that you are using `gpt-4o-mini` and that your system prompt is concise.

---

## Next Step
Follow [@letagentswork](https://instagram.com) for more practical AI builds that give you your deep work hours back.