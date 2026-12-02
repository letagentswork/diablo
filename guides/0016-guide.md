# The Pedal & Spoke Booking System
Save eight hours a week by letting AI handle your repair schedule.

---

### What You Need
*   **Make.com:** To connect your apps. (Free tier: 1,000 operations/month).
*   **Google Calendar:** To track your shop hours and repair slots. (Free).
*   **OpenAI Account:** To power the booking logic. (Pay-as-you-go, roughly $5/month).
*   **Twilio:** To send automated text reminders. (Free trial, then pay-per-text).

---

### Step-by-Step Build

#### Step 1: Set Up Your Calendar
1. Create a dedicated Google Calendar called "Shop Repairs."
2. Block out your working hours (e.g., Tuesday–Saturday, 9 AM–6 PM).
3. Set standard 45-minute slots for tune-ups and repairs.

#### Step 2: Build the Slot Finder Agent
1. Open Make.com and create a new scenario.
2. Add a **Webhook** trigger to catch customer booking requests.
3. Add a **Google Calendar: Search Events** module to scan your "Shop Repairs" calendar for open slots.
4. Add an **OpenAI** module with this exact prompt:
   > "You are a friendly bike shop receptionist at Pedal & Spoke. Look at these open calendar times: [Insert Google Calendar Output]. Match the customer's request to the closest open slot. Reply with only the confirmed time or ask for clarification if nothing matches."
5. Output the confirmed time back to your booking page or chat widget.

#### Step 3: Set Up the Reminder Texts
1. In Make.com, set up a new scenario with a **Google Calendar** trigger: *Watch Events*.
2. Set the filter to trigger **24 hours before** the event start time.
3. Add a **Twilio: Send a Message** module.
4. Use this text template:
   > "Hey! This is Pedal & Spoke confirming your repair tomorrow at [Time]. Reply C to confirm or R to reschedule."
5. Clone this scenario for the **2-hour prior** reminder.

#### Step 4: Automate the Rescheduler & Waitlist
1. Create a trigger in Make.com for incoming SMS replies via Twilio.
2. Set a filter: If the reply contains "R" (Reschedule):
   * Add a **Google Calendar: Delete Event** module to free up the slot.
   * Trigger an **OpenAI** module to check the waitlist queue (stored in a simple Google Sheet).
   * Automatically email the first person on the waitlist with a direct link to claim the newly opened gap.

---

### Common Mistakes & Fixes

*   **Mistake:** Texts sending at weird hours (like 3 AM).
    *   *Fix:* Add a Make.com router and time filter so automated texts only fire between 9 AM and 8 PM.
*   **Mistake:** Double bookings during lunch breaks.
    *   *Fix:* In Google Calendar, set your lunch hour as "Busy" so the Slot Finder agent automatically skips it.
*   **Mistake:** OpenAI returning too much conversational fluff in texts.
    *   *Fix:* Add a system prompt constraint: "Keep all SMS replies under 160 characters."

---

### Next Step
Want more workflow builds like this? Follow **@letagentswork** for weekly automation blueprints.