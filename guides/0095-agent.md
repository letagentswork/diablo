# The Free 24/7 Onboarding Agent
*Build your own client onboarding bot in 10 minutes without writing a single line of code.*

## What You Need
*   **Google Account:** Access to Google Gemini.
*   **Your Onboarding Workflow:** A copy of your standard client intake questions or email templates.
*   **Cost:** **$0.** Gemini's custom agent builder (Gems) is currently free for standard Google users. *(Check your Google Workspace settings if you are on an enterprise plan, as admin permissions can vary).*

---

## Step-by-Step Setup Guide

**1. Open Gemini**
Go to [gemini.google.com](https://gemini.google.com) and log in with your Google account.

**2. Create a Custom Agent**
Look at the left sidebar. Click on **Gems** (or the custom agent builder option, depending on your UI version) and select **New Gem**. 

**3. Set Your System Instructions**
Name your agent something practical, like *Agency Onboarding Bot*. In the instructions box, paste your workflow using this exact framework:

> *Copy and paste this prompt:*
> "You are a 24/7 client onboarding assistant for [Your Agency Name]. Your job is to welcome new clients, collect their project requirements step-by-step, and schedule their kickoff call. 
> 
> Follow these rules:
> 1. Always greet the client warmly.
> 2. Ask these three questions one at a time: [Insert your questions here].
> 3. Once answered, provide a link to my calendar to book a kickoff call.
> 4. Keep your tone professional, friendly, and concise."

**4. Connect Your Workspace**
Toggle on the **Google Workspace** extension in your Gemini settings. This allows the agent to draft confirmation emails in Gmail and check your Google Calendar availability without writing any code.

**5. Test Your Agent**
Use the preview window on the right. Pretend to be a new client. Run through your onboarding flow at least three times to make sure the agent follows your script and stays on brand. 

**6. Save and Run**
Click save. Your agent is now ready to handle incoming client inquiries around the clock.

---

## Common Mistakes & Fixes

*   **Mistake:** The agent gives generic answers.
    *   **Fix:** Your system instructions are too broad. Add exact scripts, specific questions, and strict rules on what the agent should *not* say.
*   **Mistake:** The bot forgets to collect important data.
    *   **Fix:** Use a numbered checklist in your prompt instructions. Tell the agent not to move to the scheduling step until all previous data points are collected.
*   **Mistake:** Integration errors with email or calendar.
    *   **Fix:** Re-authenticate your Google Workspace extensions in the Gemini settings menu and ensure your browser isn't blocking pop-ups.

---

Want more practical automation guides like this? Follow **@letagentswork** for weekly setups that save you time.