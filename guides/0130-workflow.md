# Automate Late-Night Restaurant Bookings with AI Agents
Get a free step-by-step guide to build a booking agent that confirms bookings after hours without extra fees.

## What You Need
- n8n account (free)
- Claude account (free, with paid options for high volume)
- WhatsApp Business account (free, with paid options for high volume)
- Google Calendar account (free)
- Cost: only pay a tiny fraction of a cent per message (check current pricing on Claude and WhatsApp Business websites)

## Step-by-Step Guide
1. Sign up for n8n and create a new workflow.
2. Add a WhatsApp trigger node and set up your WhatsApp Business account.
3. Add a Claude node and set the prompt to: "Check availability for {{date}} at {{time}}" (replace {{date}} and {{time}} with customer input).
4. Connect the Claude node to a Google Calendar node and set the event creation settings.
5. Add a response node to send booking confirmations to customers.
6. Configure the workflow to update your Google Calendar with new bookings.
7. Test the workflow with a sample booking request.

## Common Mistakes and Fixes
- Make sure to connect the correct WhatsApp Business account to your n8n workflow.
- Check that your Google Calendar is set to the correct timezone.
- If bookings are not being updated, check the Claude node prompt for errors.

## Next Step
Follow @letagentswork for more automation tutorials and workflow ideas.