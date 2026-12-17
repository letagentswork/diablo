# Build Your Own Free AI Stock Screener
**Promise:** Run professional-grade market research on your laptop for zero dollars a month.

---

### What You Need
*   **Python:** Free programming language (download from python.org).
*   **VS Code:** Free code editor to write and run your script.
*   **Google Gemini API Key:** Free tier via Google AI Studio (generous limits for personal use).
*   **Cost:** $0/month. 

---

### Step-by-Step Guide

#### Step 1: Install Python and Your Editor
Download and install Python. Make sure to check the box that says "Add Python to PATH" during installation. Open VS Code.

#### Step 2: Grab Your Free API Key
1. Go to Google AI Studio.
2. Sign in with your Google account.
3. Click **Get API Key** and copy your unique key. Save it somewhere safe.

#### Step 3: Install the Required Tools
Open your terminal (or command prompt) and type this command to install the stock data library:
```bash
pip install yfinance google-generativeai
```

#### Step 4: Run the Research Script
Create a new file named `screener.py` in VS Code. Paste this code, replace `YOUR_API_KEY` with your actual Gemini key, and hit run:

```python
import google.generativeai as genai
import yfinance as yf

# Configure your free Gemini API key
genai.configure(api_key="YOUR_API_KEY")

# Pull live stock data (Example: Apple)
ticker = yf.Ticker("AAPL")
financials = ticker.financials
balance_sheet = ticker.balance_sheet

# Prompt the AI to check for red flags
prompt = f"""
Analyze this company's recent financials and balance sheet. 
Look for margin compression, high debt, and red flags. 
Give me a clear, practical summary for a retail investor.

Financials:
{financials}

Balance Sheet:
{balance_sheet}
"""

model = genai.GenerativeModel("gemini-1.5-flash")
response = model.generate_content(prompt)

print(response.text)
```

---

### Common Mistakes and Fixes

*   **Error: `ModuleNotFoundError`**
    *   *Fix:* You forgot to install the libraries. Run `pip install yfinance google-generativeai` again in your terminal.
*   **Error: API Rate Limit Reached**
    *   *Fix:* The free tier has limits per minute. Add a small pause (`import time; time.sleep(2)`) between requests if you are scanning multiple stocks at once.
*   **Script can't find SEC data**
    *   *Fix:* Make sure your internet connection is active and `yfinance` is updated to the latest version (`pip install --upgrade yfinance`).

---

### Next Step
Follow @letagentswork for more practical AI workflows that save you money.