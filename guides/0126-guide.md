# Run AI Locally and Save Your Cash
Stop paying monthly cloud fees. Run powerful AI right on your computer for free.

## What You Need
*   **A Computer:** Mac, Windows, or Linux (8GB RAM minimum recommended).
*   **Ollama:** The free software that makes local AI possible.
*   **Accounts:** None. You do not need to sign up for anything.
*   **Cost:** $0. Completely free.

---

## Step-by-Step Setup Guide

### Step 1: Download Ollama
1. Go to the official website: [ollama.com](https://ollama.com).
2. Click **Download** for your operating system (Mac, Windows, or Linux).
3. Install the application just like any normal software.

### Step 2: Open Your Terminal
*   **Mac:** Press `Command + Space`, type `Terminal`, and hit Enter.
*   **Windows:** Press the Windows key, type `Command Prompt` (or `PowerShell`), and hit Enter.

### Step 3: Download and Run an AI Model
1. Copy this exact command and paste it into your terminal:
   ```bash
   ollama run llama3
   ```
2. Hit Enter. 
3. Wait for the download to finish. (The size is roughly 4.7 GB, so this depends on your internet speed).

### Step 4: Test Your Offline AI
1. Once the download finishes, you will see a `>` prompt in your terminal.
2. Type your question or prompt right there. For example:
   ```text
   > Write a polite email declining a meeting.
   ```
3. Hit Enter. The AI will generate your answer instantly, without using the internet or sending data to the cloud.

*To exit the chat at any time, type `/exit` and press Enter.*

---

## Common Mistakes and Fixes

*   **Mistake:** Your computer fans get very loud or responses are extremely slow.
    *   **Fix:** Your computer might be low on memory. Close heavy apps like Google Chrome. Alternatively, try a smaller model by typing `ollama run phi3` in your terminal instead.
*   **Mistake:** The terminal says "command not found: ollama".
    *   **Fix:** Ollama is not installed correctly or your terminal needs to be restarted. Close your terminal, reopen it, and try again. Make sure the Ollama app is running in your system tray/menu bar.

---

Want to build more practical AI systems without the fluff? Follow **@letagentswork** for more simple guides.