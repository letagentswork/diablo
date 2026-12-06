# The Free AI Instagram Agent
Run your agency workflows without the monthly software tax.

## What You Need
*   **A computer:** Mac or Windows. (Free)
*   **GitHub account:** To access the open-source files. (Free)
*   **Instagram Business Account:** Linked to a Facebook Page. (Free)
*   **Meta Developer Account:** To create your app connection. (Free)
*   **OpenAI API Key:** For the AI brain. (Free tier available)
*   **Total Monthly Cost:** $0.

---

## Step-by-Step Guide

### Step 1: Install the basics
If you don't have them yet, download and install two free tools:
1. **Git** (git-scm.com) - lets your computer download the code.
2. **Node.js** (nodejs.org) - runs the application.

### Step 2: Clone the repository
Open your terminal (Command Prompt on Windows, Terminal on Mac) and run this command:
```bash
git clone https://github.com/letagentswork/instagram-agent-free.git
```
Then, move into the new folder:
```bash
cd instagram-agent-free
```

### Step 3: Install dependencies
In the same terminal window, run:
```bash
npm install
```
This downloads the required packages automatically.

### Step 4: Configure your environment
1. Find the file named `.env.example` in the folder.
2. Duplicate it and rename the copy to just `.env`.
3. Open it in any text editor and paste your credentials:
```env
PORT=3000
OPENAI_API_KEY=your_openai_key_here
INSTAGRAM_BUSINESS_ID=your_ig_id_here
META_ACCESS_TOKEN=your_meta_token_here
```
*(Check Meta's Graph API documentation for how to generate your Page Access Token and Instagram Business ID).*

### Step 5: Connect your Instagram account
1. Go to developers.facebook.com and create a free app with Instagram Graph API access.
2. Link your Meta app webhook to your local server URL (use a free tool like ngrok if testing locally: `ngrok http 3000`).

### Step 6: Set your rules and schedule
Open the `config.json` file. Set your weekly posting times and automated reply triggers like this:
```json
{
  "autoReplyEnabled": true,
  "keywordTrigger": "WORKFLOW",
  "replyMessage": "Hey! Check your DMs for the link."
}
```

### Step 7: Launch your agent
Back in your terminal, start the tool:
```bash
npm start
```
Your local server is now running. It will handle incoming comments and DMs around the clock.

---

## Common Mistakes & Fixes

*   **Mistake:** Terminal says `'git' is not recognized as an internal or external command.`
    *   **Fix:** You skipped Step 1. Install Git from git-scm.com, restart your terminal, and try again.
*   **Mistake:** Automated replies aren't posting to Instagram.
    *   **Fix:** Double-check that your Instagram account is switched to a *Business* profile and properly linked to a Facebook Page in Meta Business Suite.
*   **Mistake:** API errors in the console.
    *   **Fix:** Verify your OpenAI API key has active credit or is on the active free tier.

---

## Next Step
Follow [@letagentswork](https://instagram.com/letagentswork) for more open-source AI builds that keep your software budget at zero.