# The 24/7 Google Client Onboarding Agent
**Promise:** Clear your inbox and automate client onboarding every single night without writing a single line of code.

---

### What You Need
*   **Google Workspace Account:** Access to Google’s latest workflow and Gemini integration tools. (Check your Google Workspace dashboard to confirm feature availability in your region).
*   **Gmail:** Connected to your primary business email.
*   **Cost:** $0. Runs entirely in the cloud.

---

### Step-by-Step Guide

**1. Open the Workflow Builder**
*   Open your browser and navigate to Google Workspace Studio (or your Google Workspace automation dashboard).
*   Select **Create Blank Workflow**.

**2. Connect Your Inbox**
*   Add a **Gmail Trigger** node.
*   Set the trigger event to **New Email Received**.
*   Apply a filter so it only catches emails with specific keywords like "Onboarding" or "New Client" to keep things organized.

**3. Add the Gemini Node**
*   Click **Add Node** and select **Gemini AI**.
*   Paste this exact prompt into the node instructions:
    > "Act as my executive assistant. Read the incoming client email. Draft a friendly, professional reply confirming receipt, outlining our next steps, and asking for any missing project details. Keep it under 150 words."

**4. Set the Schedule Trigger**
*   Add a time-based or background trigger to batch-process your requests, or let it run in real-time.
*   Set it to run 24/7 in the cloud so local browser limits never shut it down.

**5. Test and Deploy**
*   Send a test email to your connected inbox.
*   Check the workflow run history to ensure Gemini drafts the reply correctly.
*   Toggle the workflow to **Live**.

---

### Common Mistakes & Fixes

*   **Mistake:** Gemini outputs overly generic or robotic replies.
    *   **Fix:** Update the prompt in Step 3 with a short example of your actual writing style. 
*   **Mistake:** The agent triggers on spam or personal emails.
    *   **Fix:** Tighten your Gmail filter in Step 2 to only trigger on specific subject lines or labeled emails.

---

### Next Step
Want more practical workflows that save you hours every week? 
Follow **@letagentswork** for zero-hype automation guides.