# The Offdefault AI Workflow Blueprint
*Build a reliable lead-routing backend without the tech headache.*

---

### What You Need
*   **n8n Account:** The core automation engine. (Cloud has a free trial; self-hosting via Docker is free minus server costs).
*   **Database:** Airtable or Google Sheets. (Free tiers work fine to start).
*   **Notification App:** Slack, Telegram, or Discord. (Free plans are plenty).
*   **AI API Key:** OpenAI or Anthropic account. (Pay-as-you-go, usually under $5 a month for standard business volume).

---

### Step-by-Step Guide for Non-Coders

**Step 1: Create your trigger**
*   Open n8n and click "New Workflow".
*   Add a **Webhook** node or a **Form Trigger** node.
*   This acts as the front door for your incoming leads or customer support tickets.

**Step 2: Add the AI processing node**
*   Add an **OpenAI** (or Basic LLM Chain) node right after your trigger.
*   Connect it to your AI provider using your API key.
*   Paste this exact system prompt into the node settings:
    > "You are a helpful customer support assistant for [Your Company Name]. Read the incoming message, extract the user's name, email, and core request. Summarize the request in one sentence using a [friendly and professional] tone. Do not make up facts."

**Step 3: Connect your database**
*   Add an **Airtable** (or Google Sheets) node after the AI node.
*   Set the action to **Create Record**.
*   Map the data fields: drag the extracted name, email, and AI summary straight into your table columns.

**Step 4: Set up instant team alerts**
*   Add a **Slack** (or Telegram) node at the end of the chain.
*   Set the action to **Send Message**.
*   Use this message template: 
    > "New lead alert! 🚨 Name: {{ $json.name }} | Email: {{ $json.email }} | Summary: {{ $json.summary }}"

**Step 5: Test and turn it on**
*   Click **Execute Workflow** in n8n.
*   Send a test submission through your trigger form.
*   Check your database and Slack to confirm the data flowed correctly.
*   Toggle the workflow to **Active**. It now runs quietly in the background every day.

---

### Common Mistakes and Fixes

*   **Mistake:** Hardcoding your API keys directly into text fields.
*   **Fix:** Always use n8n's **Credentials** manager to securely store and pull your API keys.
*   **Mistake:** Workflows breaking silently when a lead sends weird formatting.
*   **Fix:** Add an **Error Trigger** node to your project canvas that alerts your Slack channel if any step fails.

---

*Want us to build, test, and maintain this exact zero-maintenance system for you in five business days? Reply to our Reel with **SETUP**.*

Follow **@letagentswork** for more practical automation guides.