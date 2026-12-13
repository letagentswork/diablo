# Side-by-Side AI Model Comparison Guide
**Stop wasting hours switching tabs. Compare Claude, GPT, and Gemini in one live spreadsheet instantly.**

---

### What You Need
*   **Gentable account:** Free. (Sign up at gentable.com)
*   **API Keys:** You will need your own API keys for the AI providers you want to use (OpenAI for GPT, Anthropic for Claude, Google for Gemini). 
*   **Cost:** Gentable is free to use. Note that AI providers charge a tiny fraction of a cent per prompt via their APIs, but basic testing costs almost nothing.

---

### Step-by-Step Build Guide (No Coding Required)

**1. Create your workspace**
*   Go to Gentable.com and log into your free account.
*   Open a new blank spreadsheet.

**2. Add your AI API keys**
*   Navigate to your account settings or integrations tab.
*   Paste your OpenAI, Anthropic, and Google Gemini API keys. 
*   *Tip:* Keep these keys private. Never share them publicly.

**3. Set up your comparison columns**
*   Label Column A: `Prompt`
*   Label Column B: `GPT-4o` (or your preferred OpenAI model)
*   Label Column C: `Claude 3.5 Sonnet`
*   Label Column D: `Gemini 1.5 Pro`

**4. Enter your master prompt**
*   Click into cell `A2`.
*   Type your test prompt. Example: *"Write a three-sentence cold email to a local bakery offering social media help."*

**5. Apply the AI functions**
*   In cell `B2`, type the Gentable formula to call OpenAI: `=GPT(A2)`
*   In cell `C2`, type the formula for Anthropic: `=CLAUDE(A2)`
*   In cell `D2`, type the formula for Google: `=GEMINI(A2)`
*   Hit Enter and watch all three outputs generate side by side.

---

### Common Mistakes and Fixes

*   **Error: `#API_KEY_MISSING` or `#AUTH_ERROR`**
    *   *Fix:* Double-check that you pasted the correct API key into Gentable settings. Ensure your AI provider accounts have an active billing method linked (even a $5 credit is enough to start).
*   **Error: Outputs are taking too long**
    *   *Fix:* Large models can take a few seconds to think. If it hangs, refresh the sheet or check your internet connection.
*   **Mistake: Hitting token limits**
    *   *Fix:* Keep your test prompts concise so you don't burn through API credits testing massive documents.

---

Follow @letagentswork for more practical AI workflows that save you time.