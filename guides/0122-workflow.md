# The Northpaw Grooming Workflow
Automate your salon bookings and marketing for just $4 a month.

## What You Need
* **Cal.com:** Free tier works for basic appointment scheduling.
* **Twilio:** Pay-as-you-go account. Expect about $4 monthly for standard SMS reminder volume.
* **Make.com:** Free tier handles the connections between your tools.
* **AI API (OpenAI or Anthropic):** Powers your four marketing agents (pennies per run).

---

## Step-by-Step Build Guide

### Step 1: Set Up Your Booking Page
1. Create a free account at Cal.com.
2. Set your available salon hours and service types (e.g., Small Dog Grooming, Full Bath).
3. Grab your unique booking link.

### Step 2: Add SMS Reminders with Twilio
1. Create a Twilio account and buy a local phone number.
2. In Make.com, create a new scenario triggered by **Cal.com: New Booking**.
3. Add a **Twilio: Send Message** module.
4. Paste this exact prompt/template into the message body:
   > "Hi [Client Name], reminder: your appointment at Northpaw Grooming is locked in for [Date/Time]. Reply C to confirm or R to reschedule."
5. Test the scenario to ensure texts fire instantly.

### Step 3: Build Agent 1 – Idea Finder
1. In Make.com, set a weekly schedule trigger (e.g., every Monday at 8 AM).
2. Connect an OpenAI module using this exact system prompt:
   > "You are a content researcher for a pet grooming salon. Review the last week of customer inquiries. Extract the 10 most frequent questions clients asked about grooming, pricing, or pet care. Output them as a clean bulleted list."

### Step 4: Build Agent 2 – Post Drafter
1. Chain the output of Agent 1 into a second OpenAI module.
2. Use this exact prompt:
   > "Take the following question: [Insert Question from Idea Finder]. Write 3 distinct social media posts for it: 
   > 1. A short, punchy tip. 
   > 2. A relatable story-driven post. 
   > 3. A direct answer addressing a customer pain point. 
   > Keep the tone friendly, practical, and casual."

### Step 5: Build Agent 3 & 4 – Scheduler & Reporter
1. **Scheduler:** Send the drafted posts into a Google Sheet or your scheduling tool (Buffer/Later) queue for review.
2. **Reporter:** Add a final AI module on Friday afternoon with this prompt:
   > "Summarize the posts created and scheduled this week. Output a clean, single-page summary highlighting topics covered and posting status."

---

## Common Mistakes and Fixes

* **Mistake:** Twilio messages fail to deliver.
  * **Fix:** Complete the basic A2P 10DLC brand registration inside your Twilio dashboard. It takes five minutes and stops carriers from blocking automated texts.
* **Mistake:** AI post drafts sound robotic or overly corporate.
  * **Fix:** Add a brand voice constraint to your prompt, like: *"Write like a local business owner texting a regular customer. No jargon, no hype."*

---

## Next Step
Want more practical builds like this? Follow **@letagentswork** for weekly automations that actually save time.