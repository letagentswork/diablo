# The 24/7 Chiropractic Booking Workflow
*Turn late-night website visitors into booked patients before your doors even open.*

## What You Need
*   **Typebot:** For the chat widget (Free tier / Open-source). Cost: $0.
*   **Google Calendar:** To manage your schedule. Cost: $0.
*   **Make.com:** To connect the chat to your calendar (Free tier: 1,000 ops/month). Cost: $0.

Total monthly cost: **$0**.

---

## Step-by-Step Build Guide

### Step 1: Create the Chat Widget
1. Create a free account on Typebot.io.
2. Start a new bot from scratch.
3. Add a welcome message block with this exact prompt:
   > "Hi there! Looking to book an adjustment? Drop your name and phone number, and let's find an open spot."
4. Add input blocks to collect:
   * First Name
   * Phone Number
   * Preferred Day/Time

### Step 2: Connect Your Calendar
1. Open Google Calendar and ensure your working hours are up to date.
2. Create a specific calendar called "Clinic Bookings" so these appointments stand out.

### Step 3: Build the Automation
1. Log into Make.com and create a new scenario.
2. **Module 1:** Set the trigger to **Typebot > Watch Responses**. Link it to your bot.
3. **Module 2:** Add **Google Calendar > Create an Event**. 
4. Map the data:
   * *Calendar:* Clinic Bookings
   * *Start Date:* Map the time selected in the chat widget.
   * *Attendee:* Map the patient's phone number and name.
5. Save and turn the scenario ON.

### Step 4: Embed on Your Website
1. In Typebot, click "Share".
2. Copy the standard iframe or popup script.
3. Paste it into the footer of your chiropractic website (works on WordPress, Squarespace, and Wix).

---

## Common Mistakes & Fixes

*   **Mistake:** Double-booking during lunch or days off.
    *   **Fix:** In your Google Calendar settings, set your exact working hours. In Make.com, add a filter to only accept bookings within those hours.
*   **Mistake:** Patients submit incomplete info.
    *   **Fix:** In Typebot, toggle the "Required field" switch ON for both the phone number and name blocks.

---

Want more zero-cost automations for your practice? Follow **@letagentswork** for weekly builds.