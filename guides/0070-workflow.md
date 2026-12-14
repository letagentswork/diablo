# Client Onboarding Agent Pipeline
Build your own zero-bloat onboarding system in 15 minutes.

## What You Need
*   **n8n:** Free if self-hosted (via Docker or desktop app). 
*   **Claude API (Anthropic):** Pay-as-you-go. Costs pennies per run.
*   **Notion:** Free account for your project portals.
*   **Slack:** Free workspace for team alerts.
*   **Intake Form (Typeform/Tally):** Free tier works great.

---

## Step-by-Step Build Guide

### Step 1: Capture the Form Submission
1. Open your n8n dashboard and create a new workflow.
2. Add a **Webhook** node as your trigger.
3. Paste the webhook URL into your intake form's submission settings.
4. Submit a test form response so n8n captures the raw data structure.

### Step 2: Parse the Scope with Claude
1. Add an **Anthropic** node (or an HTTP Request node connected to the Claude API).
2. Set the Model to `claude-3-5-sonnet-20241022`.
3. Use this exact prompt in the system message:
   > "You are an expert operations manager. Extract the client name, project scope, key deliverables, and timeline from the raw intake data provided. Format the output as clean JSON."
4. Map your form's text field into the user message parameter.

### Step 3: Generate the Notion Project Portal
1. Add a **Notion** node to your workflow.
2. Set the resource to **Page** and operation to **Create**.
3. Select your parent page or database.
4. Map Claude's JSON output into the page title and content properties. This builds a custom portal automatically.

### Step 4: Notify Your Team in Slack
1. Add a **Slack** node to the end of your workflow.
2. Set the operation to **Post Message**.
3. Select your team channel.
4. Use this message template:
   > "🚀 New client onboarded! Client: `{{ $json.client_name }}`. Notion portal created. Let's get to work."

---

## Common Mistakes & Fixes

*   **Mistake:** Claude returns broken JSON that breaks the Notion step.
    *   **Fix:** Update your Claude prompt to explicitly state: "Return valid JSON only. Do not include markdown code blocks or conversational text."
*   **Mistake:** Notion node throws a "permission denied" error.
    *   **Fix:** Open your Notion integrations settings and ensure your n8n integration has access to the specific parent page or database you are writing to.

---

Want more practical builds like this? Follow **@letagentswork**.