# 48-Hour Agency Service Workflow Guide
Get a guaranteed 48-hour response time for your B2B conversions with our step-by-step guide.

## What You Need
- n8n account (free)
- Email account (free, e.g., Gmail)
- AI writer tool account (e.g., Language Tool, free plan available)
- Total cost: less than $5 per month

## Steps to Set Up Your Workflow
1. **Create an n8n workflow**: Log in to your n8n account, click on "Workflows" and then "Add Workflow". Name your workflow (e.g., "48-Hour Agency Service").
2. **Add a trigger node**: Click on "Add Node", search for "Webhook", and select it. Configure the node with "HTTP Method" set to "POST" and "Path" to a unique string (e.g., "/lead").
3. **Create an AI agent node**: Search for "Language Tool" (or your chosen AI writer tool), select it, and configure the node with your AI writer tool credentials. Set the "Prompt" to: "Write a personalized email to a lead based on their company name and industry".
4. **Add an email node**: Search for "Email" (e.g., "Gmail"), select it, and configure the node with your email account credentials. Set the "To" field to the lead's email address and the "Body" field to the output of the AI agent node.
5. **Add a delay node**: Search for "Delay", select it, and set the "Delay" to "48 hours".
6. **Add a second email node**: Repeat step 4, but set the "Body" field to a follow-up email message (e.g., "Following up on our previous email...").
7. **Connect the nodes**: Connect the nodes in the following order: Trigger -> AI Agent -> Email -> Delay -> Email.
8. **Test your workflow**: Click on "Execute Workflow" and test your workflow with a sample lead.

## Common Mistakes and Fixes
- **Incorrect node configuration**: Check your node settings and credentials.
- **Workflow not triggering**: Check your webhook URL and test it with a tool like Postman.
- To check if your AI writer tool or email service has specific requirements or restrictions, visit their official documentation.

## Next Step
Follow @letagentswork for more workflow guides and tips on automating your agency service.