# Build Your Own Cold Outreach Lead Enricher Pipeline
Get a fully automated lead enrichment pipeline for just $1.20 a month.

- What you need: 
  - A server (e.g. a $5/month DigitalOcean droplet)
  - n8n (free, open-source workflow automation tool)
  - Google Sheets (free)
  - Claude API account (free, with $1.20/month API credits)
  - A Gmail account (free)

1. Set up your server: Create a new DigitalOcean droplet with Ubuntu 22.04 and note the IP address.
2. Install n8n: Run `curl -L https://n8n.io/install.sh | bash` in your server terminal.
3. Create a new n8n workflow: Go to `http://your-server-ip:5678` and click the "Add Workflow" button.
4. Add the first node: Search for "Google Sheets" and select "Read", then enter your Google Sheets credentials and set "Range" to `A1:Z`.
5. Add the second node: Search for "Function" and select "Execute", then enter `const cleanedData = []; items.forEach(item => { if (item.email) { cleanedData.push(item); } }); return cleanedData;` to clean the data.
6. Add the third node: Search for "HTTP Request" and select "Send", then enter `https://api.claude.ai/v1/generate` and set "Headers" to `Content-Type: application/json` and "Body" to `{ "prompt": "Write a personalized icebreaker hook for {{email}}", "max_tokens": 100 }`.
7. Connect the nodes: Drag and drop the nodes to connect them in order.
8. Save and test the workflow: Click the "Save" button and then the "Execute" button to test the workflow.

Common mistakes and fixes:
- Make sure to replace `your-server-ip` with your actual server IP address.
- Check that your Google Sheets credentials are correct and that the sheet is shared with the agent scraping the leads.
- If the Claude API returns an error, check that your API credits are not exhausted and that the prompt is correctly formatted.

Next step: Follow @letagentswork for more workflow automation guides and tips.