# Self-Hosted AI Setup Guide
Run powerful AI locally for free, keep your data private, and drop your monthly software bills to zero.

## What You Need
* **Hardware:** A computer (Mac, Windows, or Linux) with at least 8GB of RAM (16GB+ recommended for best speed).
* **Tools:** 
  * Ollama (Free)
  * Llama 3 model (Free)
  * Open WebUI (Free)
* **Total Cost:** $0. No credit card required.

---

## Step-by-Step Installation

### Step 1: Install Ollama
Ollama lets you run large language models directly on your machine.
1. Go to [ollama.com](https://ollama.com).
2. Download the installer for your operating system (Mac, Windows, or Linux).
3. Run the installer and follow the standard setup prompts. 
4. Check your system tray (Windows) or menu bar (Mac) to make sure the Ollama icon is running.

### Step 2: Download Llama 3
Now you need a model to run inside Ollama. 
1. Open your Terminal (Mac) or Command Prompt / PowerShell (Windows).
2. Copy and paste this exact command, then hit Enter:
   ```bash
   ollama run llama3
   ```
3. Wait for the download to finish. Once it completes, you can type a test message right there in your terminal to chat with it. Type `/bye` to exit the terminal chat.

### Step 3: Install Open WebUI
Give your local AI a clean, ChatGPT-style interface using Open WebUI.
1. Make sure you have Docker Desktop installed (it's free at docker.com).
2. Open your terminal again and paste this exact command to launch the interface:
   ```bash
   docker run -d -p 3000:8080 --add-host=host.docker.internal:host-gateway -v open-webui:/app/backend/data --name open-webui --restart always ghcr.io/open-webui/open-webui:main
   ```
3. Wait a minute for Docker to pull and start the container.

### Step 4: Connect and Customize
1. Open your web browser and go to: `http://localhost:3000`
2. Create your local admin account (this data stays strictly on your computer).
3. Open WebUI will automatically detect Ollama and your Llama 3 model.
4. Go to **Settings > General** to tweak your dashboard themes, response parameters, and system prompts to fit your workflow.

---

## Common Mistakes & Fixes

* **Mistake:** Open WebUI says "Model not found" or won't generate text.
  * **Fix:** Make sure the Ollama application is actively running in your computer's background (check your menu bar or system tray). 
* **Mistake:** The terminal says "docker command not found" during Step 3.
  * **Fix:** Make sure Docker Desktop is downloaded, installed, and currently open on your computer before running the command.
* **Mistake:** Responses are very slow.
  * **Fix:** Local AI relies heavily on your computer's processor and RAM. Close heavy background apps like video editors or games while using the model.

---

Love this setup? Follow @letagentswork for more practical guides on building your solo business stack without the software bloat.