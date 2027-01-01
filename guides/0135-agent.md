# Voice-Control Your Mac with AI
Turn your voice into a background agent that handles multi-step Mac workflows without manual clicks.

## What You Need
* **An Apple Silicon or Intel Mac** running macOS.
* **Voicedive** (Free, open-source tool by KinGao294 on GitHub).
* **OpenRouter Account** (or another supported AI provider key).
* **Cost:** The app is 100% free. Local audio transcription costs $0. AI execution uses standard OpenRouter API token rates (pennies per day for normal use).

---

## Step-by-Step Setup Guide

### 1. Download the App
* Go to GitHub and search for **KinGao294/voicedive**.
* Navigate to the **Releases** tab and download the latest macOS app build.

### 2. Install and Grant Permissions
* Drag the app into your **Applications** folder and open it.
* If macOS blocks the app, go to **System Settings > Privacy & Security**, scroll down, and click **Open Anyway**.
* Grant microphone access when prompted. (Audio processing happens locally on your device).

### 3. Add Your AI Provider Key
* Open the **Voicedive settings panel**.
* Paste your **OpenRouter API key** into the designated field. 
* Select your preferred default model (e.g., Claude 3.5 Sonnet or GPT-4o mini).

### 4. Run Your First Voice Command
* Trigger the app using its shortcut.
* Speak a normal, plain-English command (e.g., "Open Safari, find the weather in Chicago, and summarize it in a TextEdit file").
* Watch the background agent execute the steps automatically.

---

## Common Mistakes and Fixes

* **Mistake:** macOS says the app "cannot be opened because it is from an unidentified developer."
  * **Fix:** Right-click (or Control-click) the app icon, select **Open**, and click **Open** in the dialog box.
* **Mistake:** The AI isn't responding or throws an error.
  * **Fix:** Check that your OpenRouter account has active credits and that you copied the API key without trailing spaces.

---

Want to automate more of your daily chores? Follow **@letagentswork** for practical, no-hype AI guides.