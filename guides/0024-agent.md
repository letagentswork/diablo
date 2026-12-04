

# The AGENT Workflow: Cut Research Time to Near Zero
Turn scattered tabs into a clean spreadsheet in under five minutes.

## What You Need
- **ChatGPT account:** Plus plan recommended for reliable web browsing ($20/mo). Free tier works but may limit live searches.
- **Google Gemini app:** Free on iOS, Android, or gemini.google.com.
- **Headphones with a mic:** Any wired or Bluetooth pair works.
- **Spreadsheet tool:** Google Sheets or Excel (free).
- *Note:* AI features update fast. Check chat.openai.com and gemini.google.com for the latest version names and availability in your region.

## Step-by-Step Setup
1. **Create your research agent.** Log into ChatGPT. Click `GPTs` > `Create a GPT`. Name it `Dots`. Set the description to `Multi-step web research assistant`.
2. **Enable browsing.** In the configuration menu, turn on `Web Browsing`. This lets the agent pull live data instead of relying on training cutoffs.
3. **Paste the system prompt.** Copy and paste this exact text into the `Instructions` box:
   ```
   You are a research agent. Your job is to find, verify, and format data.
   When given a topic, follow these steps:
   1. Search live web sources for the most recent data.
   2. Cross-check at least two sources for accuracy.
   3. Extract only the requested fields.
   4. Output the results as a clean CSV table.
   5. Include a source link for every row.
   If data is missing or unverified, state it clearly. Do not guess.
   ```
4. **Save and test.** Click `Save`. Open a new chat with `Dots`. Send a test query like: `Find the top 5 SaaS startups in fintech, their funding stage, and a source link.` Review the output. Adjust the prompt if the columns don't match your needs.
5. **Export to your spreadsheet.** Copy the CSV table from ChatGPT. Open Google Sheets. Paste it. The data will auto-align into columns. Save the file.
6. **Set up Gemini Live for voice.** Open the Gemini app. Tap the headphones icon to start `Gemini Live`. Put on your headphones. Speak naturally. Use commands like `new line`, `comma`, or `stop` to control formatting.
7. **Run the hands-free review.** Play back your research findings. Ask Gemini to summarize, flag inconsistencies, or draft client notes. It will respond in real time. You can dictate edits directly into your spreadsheet or a doc.

## Common Mistakes & Fixes
- **Agent returns outdated links.** Fix: Add `Only use sources published in the last 12 months.` to the prompt. Verify links manually if critical.
- **Gemini Live mishears technical terms.** Fix: Spell out acronyms or pause longer between words. Use `repeat that` if it cuts off.
- **CSV formatting breaks in Sheets.** Fix: Ask Dots to output `plain text CSV with no markdown formatting`. Paste using `Edit > Paste special > Paste values only`.
- **Browsing times out on heavy queries.** Fix: Split research into smaller batches. Ask for 3–5 results at a time instead of 20.

## Next Step
Save this guide. Run one test run today. Follow @letagentswork for more practical, no-fluff workflows.