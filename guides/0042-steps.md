# The Fernway Interiors Intake Pipeline
Automate your client intake from first message to custom quote without writing code.

## What You Need
- **Make.com:** For connecting your apps (Free tier includes 1,000 operations/month).
- **OpenAI (ChatGPT) Account:** For qualifying leads and drafting proposals (Pay-as-you-go, roughly $5/month).
- **Google Sheets:** To store and track your leads (Free with a Google account).
- **Your Email Provider:** To send out proposals and follow-ups.

## Step-by-Step Build

### Step 1: The Lead Catcher
*Goal:* Grab incoming enquiries from your website, emails, and direct messages.
1. Create a new scenario in Make.com.
2. Set your trigger app to watch for new form submissions or incoming lead emails.
3. Add a Google Sheets module ("Add a Row") connected to a sheet named "Client Pipeline".
4. Map the incoming data fields (Name, Email, Message) directly to your sheet columns.

### Step 2: The Qualifier
*Goal:* Score prospects instantly based on their budget and timing.
1. Add an OpenAI module ("Create a Completion") after your Google Sheets step.
2. Select model `gpt-4o-mini` to keep costs low.
3. Paste this exact prompt into the system/user message field:
   > "Analyze this client enquiry: '{{Message}}'. Extract their stated budget and timeline. Score the lead as Hot (ready now, good budget), Warm, or Cold. Output format: Score: [Score] | Reason: [Brief note]."
4. Add another Google Sheets module to update the lead's row with the AI's score.

### Step 3: The Quote Writer
*Goal:* Draft custom client proposals using your price list.
1. Add a second OpenAI module after the qualifier.
2. Paste this exact prompt into the prompt field:
   > "Draft a short, warm interior design proposal for {{Name}} based on their request: '{{Message}}'. Use these exact prices: Full room design is $2,000. Consultation is $250. Keep the tone friendly and professional."
3. Add a Google Docs module ("Create a Document") to save the generated proposal automatically.

### Step 4: The Follow-Up Agent
*Goal:* Message quiet leads on day two and day five.
1. Create a separate Make.com scenario set to run on a daily schedule.
2. Add a Google Sheets module ("Search Rows") to find leads where the status is "Contacted" and the date is 2 or 5 days old.
3. Add an Email module to send a gentle check-in template: 
   > "Hi {{Name}}, just floating this to the top of your inbox. Let me know if you have any questions about the design proposal!"

## Common Mistakes & Fixes
- **Mistake:** AI making up custom pricing.
  *Fix:* Always hardcode your exact price list directly into the Step 3 prompt. Never leave pricing up to the AI's imagination.
- **Mistake:** Scenario failing when a lead leaves a field blank.
  *Fix:* Add a filter between your trigger and your Google Sheet to stop spam or incomplete submissions.

## Next Step
Want to see how we build the rest of your backend? Follow [@letagentswork](https://instagram.com/letagentswork) for practical automation guides every week.