# Custom Claude Workflows Without the Monthly Fees
*Turn a free GitHub repository into your personal AI command center.*

## What You Need
*   **GitHub Account:** Free.
*   **Git / Terminal:** Free (built into Mac and Windows).
*   **Claude API Key:** Standard API usage costs apply based on your Anthropic usage.
*   **The Repository:** `ComposioHQ/awesome-claude-skills` (100% free to download).

## Step-by-Step Setup Guide

**Step 1: Download the Repository**
Open your computer's terminal (Command Prompt on Windows, Terminal on Mac) and run this exact command to clone the project:
```bash
git clone https://github.com/ComposioHQ/awesome-claude-skills.git
```
*(Tip: If you don't have Git installed, just go to the GitHub page, click the green "Code" button, and download the ZIP file.)*

**Step 2: Open the Workspace**
Navigate into the downloaded folder using your terminal:
```bash
cd awesome-claude-skills
```
Open this folder in any code editor (like VS Code, which is also free) to view the curated list of skills, resources, and custom workflows.

**Step 3: Choose Your Skills**
Browse through the repository's documentation to find the specific workflow templates and tools you want to add to your Claude setup.

**Step 4: Configure Your Environment**
Add your Anthropic API key to your local environment variables so your local tools can connect. Create a `.env` file in the root directory and add:
```env
ANTHROPIC_API_KEY=your_actual_api_key_here
```

**Step 5: Run Your First Command**
Follow the specific README instructions inside your chosen skill folder to launch your local agent and execute your custom workflow.

## Common Mistakes & Fixes

*   **Mistake:** Getting an "API Key Invalid" error.
    *   **Fix:** Double-check that your `.env` file is named correctly (no hidden `.txt` extension) and your key is pasted without extra spaces.
*   **Mistake:** The `git clone` command isn't working.
    *   **Fix:** Skip the terminal entirely. Download the repository as a ZIP file from GitHub, right-click to extract it, and open the folder.

Want more practical AI builds that skip the heavy subscriptions? Follow **@letagentswork** for zero-hype automation guides.