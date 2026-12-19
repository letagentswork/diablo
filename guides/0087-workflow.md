# Automated Emergency Triage & Missed-Call Intake for Veterinary Clinics: A Step-by-Step Guide
Create a 24/7 triage agent for your veterinary clinic without coding, for less than $15 a month.

## What You Need
- Twilio account (free to sign up, $1 per phone number, 1 cent per minute for incoming calls, and 1 cent per message for transcriptions)
- n8n account (free plan available, with 100 workflow executions per day)
- Google Cloud account for AI model (free to sign up, with $300 free credit)
- Your clinic's calendar (e.g., Google Calendar, free)

## Steps to Set Up Your Triage Agent
1. **Sign up for Twilio**: Go to [Twilio.com](https://www.twilio.com/) and create an account. Buy a phone number for $1.
2. **Set up Twilio for incoming calls**: In Twilio, go to Phone Numbers > Manage > Incoming Call Handling. Select "TwiML Bin" and create a new bin with the following code: `<?xml version="1.0" encoding="UTF-8"?><Response><Record maxLength="30" transcribe="true" transcriptionType="auto"/></Response>`.
3. **Create an n8n workflow**: Sign up for [n8n.io](https://n8n.io/) and create a new workflow. Add a "Webhook" node and set the HTTP method to "POST". Add a "Twilio" node and select "Send Message". Set the "From" number to your Twilio phone number.
4. **Connect Twilio to n8n**: In Twilio, go to Phone Numbers > Manage > Messaging. Set the "A message comes in" webhook to your n8n workflow webhook URL.
5. **Set up AI model for symptom checking**: Create a Google Cloud account and enable the Natural Language API. Create a new API key and add it to your n8n workflow.
6. **Add AI model node to n8n workflow**: Add a "Google Natural Language" node to your n8n workflow. Set the API key and select the "Analyze Sentiment" operation.
7. **Set up on-call vet contact**: Add a "Send Email" node to your n8n workflow and set the recipient to your on-call vet's email.
8. **Set up calendar scheduling**: Add a "Google Calendar" node to your n8n workflow and set the calendar ID to your clinic's calendar.

## Common Mistakes and Fixes
- **Twilio phone number not working**: Check that your Twilio phone number is correctly set up and that you have sufficient balance.
- **n8n workflow not executing**: Check that your n8n workflow is enabled and that you have sufficient executions available on your free plan.

## Next Step
Follow @letagentswork for more workflow automation guides and tips to streamline your veterinary clinic's operations.