# The Med Spa Midnight Booking System
Capture after-hours cosmetic leads and book consultations automatically while your front desk sleeps.

## What You Need
* **n8n:** The automation engine. Free if self-hosted on a cheap VPS, or use the n8n cloud trial.
* **Typeform or Webflow:** For the patient intake form. (Free tiers available).
* **OpenAI API Account:** Powers the AI qualification node. (Pay-as-you-go, usually under $5/month).
* **Google Calendar or Calendly:** To lock in the consultation slot. (Free tiers available).
* **Total Cost:** Less than $10 a month.

---

## Step-by-Step Setup Guide

### Step 1: Capture the Midnight Lead
1. Build a simple intake form on Typeform or your website.
2. Include fields for: Full Name, Email, Phone, Desired Treatment (e.g., Botox, Filler), and Goals.
3. Set this form as the trigger for your workflow.

### Step 2: Set Up Your n8n Webhook
1. Log into your n8n dashboard and create a new workflow.
2. Add a **Webhook** node as your trigger.
3. Paste your n8n webhook URL into the integration settings of your form builder.
4. Submit a test form to make sure n8n receives the data.

### Step 3: Add the AI Qualification Node
1. Add an **Advanced AI** node (OpenAI Chat Model) next in your workflow.
2. Select `gpt-4o-mini` for fast, cheap, and accurate responses.
3. Paste this exact system prompt into the node:
   > "You are a professional, warm medical spa receptionist. Review the patient's intake form. Check their desired treatment against basic safety guidelines. If they are a good fit, confirm their interest and prepare them for booking. Keep your tone reassuring, clinical, and welcoming. Do not give medical advice."
4. Connect the form data variables (treatment, goals) to the prompt input.

### Step 4: Automate the Booking
1. Add a **Google Calendar** or **Calendly** node after the AI node.
2. Set the action to **Create Event**.
3. Map the patient's name, email, and the AI-approved consultation time slot to the calendar fields.
4. Add an **Email (SMTP)** or Twilio node to send a confirmation text and email to the patient instantly.

---

## Common Mistakes & Fixes

* **Mistake:** The AI suggests appointment times that are already booked.
  * **Fix:** Use the native Google Calendar availability tool *before* the AI node replies, so the AI only sees open slots.
* **Mistake:** Webhook data fails to load in n8n.
  * **Fix:** Make sure your test submission happens *after* you click "Listen for test event" in n8n.
* **Mistake:** High OpenAI API costs.
  * **Fix:** Switch your model to `gpt-4o-mini`. It handles text qualification easily for a fraction of a cent per run.

---

Want more practical automation builds? Follow **@letagentswork** for weekly workflow breakdowns.