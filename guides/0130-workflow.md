# Automate Late-Night Restaurant Bookings with AI Agents
Get a step-by-step guide to save tables and boost revenue after hours.

## What You Need
- n8n account (free plan available)
- Claude account (free plan available, with limited usage)
- WhatsApp Business account (free)
- Instagram Business account (free)
- Google Sheets account (free)

## Steps to Automate Bookings
1. Connect WhatsApp to n8n: Create a new workflow, add a WhatsApp Receiver node, and set up your WhatsApp Business account.
2. Connect Instagram to n8n: Add an Instagram node, and set up your Instagram Business account.
3. Set up Claude to extract information: Create a new Claude workflow, add an "Extract Entities" node, and use the prompt `Extract name, phone number, and booking details`.
4. Set up Google Sheets to track tables: Create a new sheet, add columns for name, phone number, and booking details, and note that concurrent writes can cause issues.
5. Configure n8n to update Google Sheets: Add a Google Sheets node, set the operation to "Update", and use the sheet ID and range to update the table.

## Common Mistakes and Fixes
- Concurrent writes issue: Consider using a proper database for production.
- Claude usage limits: Check your Claude account dashboard for current usage and limits.

## Next Step
Follow @letagentswork for more automation guides and tips.