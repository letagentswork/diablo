# Local Lead-Qualification Pipeline
Stop paying monthly SaaS fees for lead scoring and run a private, zero-cost pipeline right on your laptop.

## What You Need
* **A Computer:** Mac, Windows, or Linux with at least 8GB of RAM. (Free)
* **Ollama:** Runs open-source AI models locally. (Free, open-source)
* **n8n:** Workflow automation tool. Run the community edition locally. (Free, self-hosted)
* **A Lead Form:** Tally, Typeform, or your website builder's native form. (Free tiers work)
* **Total Monthly Cost:** $0

---

## Step-by-Step Build Guide

### Step 1: Install and Fire Up Ollama
1. Download Ollama from [ollama.com](https://ollama.com) and install it.
2. Open your terminal and pull a lightweight, capable model. Run:
   ```bash
   ollama run llama3
   ```
3. Once downloaded, leave Ollama running in the background. It serves models locally on `http://localhost:11434`.

### Step 2: Set Up n8n Locally
1. The easiest way to run n8n for free is via Docker. Open your terminal and run:
   ```bash
   docker run -it --rm --name n8n -p 5678:5678 n8nio/n8n
   ```
2. Open your browser and go to `http://localhost:5678` to create your local account.

### Step 3: Create the Form Trigger
1. In n8n, create a new workflow.
2. Add a **Webhook** node as your trigger.
3. Copy the test URL and paste it into your lead form’s webhook settings (or use a tool like Tally to point submissions here).
4. Submit a test form entry so n8n captures the data (name, email, company size, budget).

### Step 4: Add the AI Scoring Node
1. Add an **HTTP Request** node (or n8n's native Ollama node if available in your version) connected to your Webhook.
2. Set the Method to `POST` and URL to `http://localhost:11434/api/generate` (use `http://host.docker.internal:11434/api/generate` if n8n is running inside Docker).
3. Set the JSON Body to evaluate the lead. Use this exact payload structure:

```json
{
  "model": "llama3",
  "prompt": "Review this lead and output only a single number from 1 to 10 for their score, followed by a brief reason. Company Size: {{$json.body.company_size}}, Budget: {{$json.body.budget}}.",
  "stream": false
}
```

### Step 5: Route the Leads
1. Add an **If** node after the AI step.
2. Set the condition: If the AI score is greater than or equal to `7`.
3. **True branch:** Connect an email or CRM node to draft a calendar booking link.
4. **False branch:** Connect a node to add them to a low-priority newsletter or send a polite decline email.

---

## Common Mistakes & Fixes

* **Mistake:** n8n throws a connection error when trying to reach Ollama.
  * **Fix:** If n8n is running in Docker, `localhost` points inside the container, not your machine. Use `http://host.docker.internal:11434` instead of `localhost:11434`.
* **Mistake:** The AI writes paragraphs instead of a clean score.
  * **Fix:** Update your prompt to demand strict formatting. Add: *"Output format must be strictly: Score: [X] - Reason: [text]"*.

---

Want more practical AI workflows that don't cost a fortune? Follow **@letagentswork**.