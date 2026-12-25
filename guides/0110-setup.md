# AutoGPT Local Setup Guide
Build your own open-source AI team without the monthly software fees.

## What You Need
*   **Git:** Free tool to download code.
*   **Python (v3.10 or higher):** Free software to run the code.
*   **AutoGPT Repository:** Free and open source from GitHub (Significant-Gravitas/AutoGPT).
*   **AI Model Access:** An OpenAI API key (or compatible LLM key). *Cost: The software is 100% free. You only pay fractions of a cent per token to OpenAI for what your agents use.*

---

## Step-by-Step Setup

### Step 1: Install the Prerequisites
1. Download and install **Python** from python.org. Check the box that says "Add Python to PATH" during installation.
2. Download and install **Git** from git-scm.com using the default settings.

### Step 2: Download AutoGPT
1. Open your terminal (Command Prompt on Windows, Terminal on Mac).
2. Type this command and press Enter to clone the repository:
   ```bash
   git clone https://github.com/Significant-Gravitas/AutoGPT.git
   ```
3. Move into the new folder by typing:
   ```bash
   cd AutoGPT
   ```

### Step 3: Install Dependencies
1. Inside the AutoGPT folder, install the required packages. Type:
   ```bash
   pip install -r requirements.txt
   ```
   *(Note: Depending on the latest release branch, you may use Poetry. Check the official GitHub README if this step fails).*

### Step 4: Add Your API Key
1. Find the file named `.env.template` in the AutoGPT folder.
2. Make a copy of it and rename the copy to `.env`.
3. Open `.env` in any text editor (like Notepad or TextEdit).
4. Find the line that says `OPENAI_API_KEY=` and paste your secret OpenAI key right after the equals sign. Save and close the file.

### Step 5: Run Your AI Agent
1. Go back to your terminal.
2. Start AutoGPT with this command:
   ```bash
   python -m autogpt
   ```
3. Type a name for your AI, give it a role (e.g., "Market Research Assistant"), and set your goals. Watch it work.

---

## Common Mistakes & Fixes

*   **Mistake:** "Python is not recognized as an internal or external command."
    *   **Fix:** You forgot to check "Add Python to PATH" during installation. Reinstall Python and make sure that box is checked.
*   **Mistake:** "Rate limit reached" or authentication errors.
    *   **Fix:** Your OpenAI account is out of funds. Add a small credit balance (e.g., $5) to your OpenAI developer billing page.
*   **Mistake:** Missing dependency errors.
    *   **Fix:** Make sure you ran `pip install` inside the exact `AutoGPT` folder.

---

Want more practical AI builds that save you money? Follow **@letagentswork**.