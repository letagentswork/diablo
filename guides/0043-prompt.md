# Erase Your Digital Footprint with Claude
**The $0 guide to kicking data brokers off your private life.**

---

### What You Need
*   **Claude Account:** Free tier is all you need.
*   **Python:** Installed on your computer (also free, takes two minutes if you don't have it).
*   **Cost:** $0. No monthly subscriptions. No hidden fees.

---

### Step-by-Step Guide

#### Step 1: Grab the Opt-Out Target
1. Go to a major data broker site (like Whitepages, Spokeo, etc.).
2. Navigate to their privacy or opt-out page.
3. Copy the URL or highlight the text of the opt-out form instructions.

#### Step 2: Give the Prompt to Claude
Open Claude and paste this exact prompt:

> "I want to remove my personal data from a data broker site. Here is the URL/text for their opt-out process: [PASTE URL OR TEXT HERE]. Write a simple, safe Python script using the `requests` library that automates submitting this removal request. Include clear comments explaining how I run it locally, and make sure it includes a polite delay between requests so it doesn't trigger anti-bot blocks."

#### Step 3: Save the Code
1. Claude will output a block of Python code.
2. Click "Copy" in the top right corner of the code block.
3. Open a simple text editor (like Notepad on Windows or TextEdit on Mac).
4. Paste the code and save the file as `remove_data.py`.

#### Step 4: Run Your Script
1. Open your terminal (Mac) or command prompt (Windows).
2. Navigate to where you saved the file (type `cd` followed by the folder path).
3. Type `python remove_data.py` and hit Enter.
4. Watch the script securely submit your removal request. 

*Note: Data brokers legally have to process these. Expect your info to drop off within a few weeks.*

---

### Common Mistakes & Fixes

*   **Mistake:** Getting a `command not found: python` error.
    *   **Fix:** You need to install Python from [python.org](https://www.python.org/). Make sure to check the box that says "Add Python to PATH" during installation.
*   **Mistake:** The script gets blocked instantly by the website.
    *   **Fix:** Ask Claude to add user-agent headers to the script so it looks like a real browser visit instead of a bot.

---

Want more practical AI builds that save you time and money? Follow **@letagentswork**.