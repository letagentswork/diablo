# Cloudflare Code Mode for AI Agents
*Stop bloating your prompts. Let Cloudflare Workers handle your agent's heavy tools at the edge.*

---

## What You Need
* **Cloudflare Account:** Free tier (gives you 100,000 requests per day).
* **An AI Agent:** Any agent setup that accepts external API endpoints or custom tools.
* **Cost:** $0. Completely free to start.

---

## Step-by-Step Setup

### Step 1: Create your Worker
1. Log in to your [Cloudflare Dashboard](https://dash.cloudflare.com/).
2. In the sidebar, click on **Workers & Pages**.
3. Click **Create application** > **Create Worker**.
4. Name your worker (e.g., `agent-code-mode`) and click **Deploy**. (Don't worry, we will change the code next).

### Step 2: Add the Tool Code
1. Once deployed, click **Edit code**.
2. Delete the default code and paste this clean starter template:

```javascript
export default {
  async fetch(request, env, ctx) {
    // Only accept POST requests from your agent
    if (request.method !== "POST") {
      return new Response("Send a POST request", { status: 405 });
    }

    try {
      const data = await request.json();
      
      // Define your custom tool logic here
      let result = `Hello from the edge! You sent: ${JSON.stringify(data)}`;

      return new Response(JSON.stringify({ success: true, output: result }), {
        headers: { "Content-Type": "application/json" },
      });
    } catch (err) {
      return new Response(JSON.stringify({ success: false, error: err.message }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      });
    }
  },
};
```

3. Click **Save and deploy** in the top right.

### Step 3: Grab Your Endpoint URL
1. Go back to your Worker's overview page.
2. Copy your `.workers.dev` URL (e.g., `https://agent-code-mode.your-subdomain.workers.dev`).

### Step 4: Connect to Your Agent
1. Open your AI agent configuration (in your code, platform, or builder).
2. Point your agent's external tool call or API action to your new Worker URL.
3. Your agent can now offload heavy functions directly to Cloudflare without clogging up your prompt window.

---

## Common Mistakes & Fixes

* **Mistake:** Your agent gets a CORS error when calling the worker.
  * **Fix:** Ensure your worker response includes headers allowing cross-origin requests (`"Access-Control-Allow-Origin": "*"`).
* **Mistake:** You updated the code, but your agent is seeing old results.
  * **Fix:** You edited the draft. Make sure you hit the blue **Deploy** button in Cloudflare so the live URL updates.

---

Want more practical agent builds without the fluff? Follow **@letagentswork**.