# Freefall Mac Agent Setup Guide
Run a private, open-source voice and screen agent on your Mac without monthly subscription fees.

## What You Need
* **A Mac:** Apple Silicon (M1/M2/M3/M4) works best for local speed.
* **Ollama:** A free tool to run AI models locally on your machine. (Cost: $0)
* **Freefall:** The open-source GitHub repository. (Cost: $0)
* **Optional:** An API key from Anthropic or OpenAI if you prefer cloud models. (Cost: Pay-per-use, entirely optional)

---

## Step-by-Step Installation

### 1. Install Ollama
Go to [ollama.com](https://ollama.com), download the Mac app, and open it. It will run quietly in your menu bar.

### 2. Download a Local Model
Open your Mac Terminal app and download a model to power the agent. Type this command and press Enter:
```bash
ollama run llama3
```
Wait for the download to finish. Once you see the chat prompt, you can close the terminal.

### 3. Get Freefall
Go to the Freefall GitHub repository. Download the project files to your computer or clone the repository.

### 4. Install and Launch
Open your terminal, navigate to the Freefall folder using the `cd` command, and run the startup commands provided in the repository README (typically `npm install` followed by `npm start`).

### 5. Connect and Test
Open the Freefall settings menu. Point the agent to your local Ollama instance (default is usually `http://localhost:11434`). Grant macOS permissions for screen recording and microphone access when prompted.

---

## Common Mistakes & Fixes

* **"Connection Refused" error:** Ollama isn't running. Check your Mac menu bar and make sure the Ollama app is open and active.
* **The agent can't see your screen:** Go to Mac **System Settings > Privacy & Security > Screen Recording**, and make sure your terminal or the Freefall app is toggled on.
* **Voice commands aren't registering:** Check your macOS microphone permissions in the Privacy & Security settings to ensure the app has access.

---

## Next Step
Want to build more practical AI tools without the software bloat? Follow **@letagentswork** for agent setups that actually save you time and money.