# Build Your Free AI Outbound Sales Agent
**Stop paying ninety-nine dollars a month for bloated software. Run custom AI outreach automatically for $0.**

---

### What You Need
*   **Claude Code:** Anthropic's official command-line tool (Free to install).
*   **GitHub Account:** Used to host your code and run automation (Free public tier).
*   **Anthropic API Key:** To power the AI generation (Standard pay-as-you-go usage, very low cost for outbound).
*   **Cost:** **$0** for software and hosting.

---

### Step-by-Step Guide

#### 1. Install Claude Code
Open your terminal application and install the official Anthropic CLI tool by running:
```bash
npm install -g @anthropic-ai/claude-code
```
Log in with your Anthropic account when prompted.

#### 2. Generate Your Outreach Script
Create a new folder on your computer for your project, open your terminal inside that folder, and launch Claude Code by typing:
```bash
claude
```
Copy and paste this exact prompt:
> "Write a Python script that reads a list of prospects from a file named leads.csv. For each prospect, use the Anthropic API to write a short, personalized outreach email based on their name and company. Print the results to the console."

Review what Claude writes, test it locally, and save the file as `outresher.py`.

#### 3. Add Your Prospect Data
Create a simple CSV file named `leads.csv` in your project folder. 
Use these exact column headers in the first row:
```csv
name,company,email
Jane Doe,Acme Corp,jane@acmecorp.com
John Smith,Beta LLC,john@betallc.com
```
Add your actual prospects underneath.

#### 4. Push Your Code to GitHub
Create a new **public** repository on GitHub. Initialize your local folder and push your files:
```bash
git init
git add .
git commit -m "Initial sales agent build"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPO-NAME.git
git push -u origin main
```

#### 5. Automate It with GitHub Actions
Create a folder structure in your workspace named `.github/workflows/`. Inside it, create a file named `outreach.yml`.

Paste this configuration to run your script every morning:
```yaml
name: Daily AI Sales Agent

on:
  schedule:
    - cron: '0 9 * * *' # Runs every day at 9:00 AM UTC
  workflow_dispatch:

jobs:
  run-agent:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.10'

      - name: Install dependencies
        run: pip install anthropic pandas

      - name: Run outreach script
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
        run: python outresher.py
```

#### 6. Add Your API Key Securely
1. Go to your repository on GitHub.
2. Click **Settings** > **Secrets and variables** > **Actions**.
3. Click **New repository secret**.
4. Name it `ANTHROPIC_API_KEY` and paste your actual API key as the value.

Push this final workflow file to GitHub (`git add .`, `git commit -m "Add GitHub Action"`, `git push`). Your agent will now run automatically every morning.

---

### Common Mistakes and Fixes

*   **Mistake:** Hardcoding your API key directly into `outresher.py`.
    *   **Fix:** Never push API keys to GitHub. Always load them using environment variables (`os.environ.get("ANTHROPIC_API_KEY")`) and store them in GitHub Secrets.
*   **Mistake:** The GitHub Action fails with a permission error.
    *   **Fix:** Go to your GitHub repository settings, navigate to **Actions** > **General**, scroll down to **Workflow permissions**, and select **Read and write permissions**.

---

Follow **@letagentswork** for more practical, zero-cost AI automation builds.