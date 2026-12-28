# Build Your 24/7 Optometry Intake Agent
**Stop losing after-hours exam bookings with a simple, reliable automated workflow.**

---

### What You Need
* **n8n:** The automation platform. (Self-hosted is free; cloud has a free trial).
* **WhatsApp Business API or Twilio:** To send and receive text messages. (Pay-per-message, roughly fractions of a cent).
* **OpenAI API Account:** Powers the AI agent. (Pay-per-token, practically pennies per lead).
* **Google Calendar:** To check live appointment availability. (Free).
* **Supabase or Airtable:** To check patient records and prescription status. (Free tiers available).

---

### Step-by-Step Build Guide

#### Step 1: Capture Incoming Messages
1. Open n8n and create a new workflow.
2. Add a **Webhook** trigger node (or the official WhatsApp Business trigger if using their cloud API).
3. Set the method to `POST`. 
4. Copy the production URL and paste it into your WhatsApp/Twilio webhook settings so incoming texts hit your n8n workflow instantly.

#### Step 2: Check the Patient Database
1. Add a **Supabase** (or Airtable) node right after your trigger.
2. Set the operation to `Get` or `List`.
3. Match the incoming phone number from the text message against your database to see if they are an existing patient and check their last prescription date.

#### Step 3: Add the AI Brain
1. Add an **Advanced AI** node chain in n8n (use the **OpenAI Chat Model** sub-node).
2. Set the model to `gpt-4o-mini` (fast, cheap, and smart enough for this).
3. Paste this exact system prompt:
   > "You are a friendly, professional front-desk assistant for an optometry clinic. Your job is to help patients book eye exams. Greet them warmly, check their request, and ask for their preferred time slot. Never invent appointment times. Always use the calendar tool to check real availability."

#### Step 4: Check Live Calendar Availability
1. Add a **Google Calendar** node.
2. Set the operation to `Get Many` (or use a tool node connected to the AI agent).
3. Filter events to look for open slots during your clinic's operating hours.

#### Step 5: Book and Confirm
1. Add a conditional `If` node to verify the slot is open.
2. If open, add a **Google Calendar** node set to `Create` an event with the patient's name and details.
3. Add a final **Twilio/WhatsApp** node to send a text confirmation: *"You're all set for your eye exam on [Date] at [Time]. See you soon!"*

---

### Common Mistakes & Fixes

* **Mistake:** The AI makes up fake appointment times that are already booked.
  * **Fix:** Make sure your AI agent uses a strict tool definition for the calendar check. Do not let it guess times from memory.
* **Mistake:** Messages aren't triggering the workflow.
  * **Fix:** Check your webhook URL in Twilio or WhatsApp. If you restart a self-hosted n8n instance without production URLs locked in, the test URL might break.

---

### Next Step
Want more practical builds like this? Follow **@letagentswork** for weekly automations that save you time and money.