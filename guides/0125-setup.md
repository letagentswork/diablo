# Build Your Own Local LLM Server
Run private AI completely offline for zero cost and keep your business data off the cloud.

---

### What You Need
*   **A Computer:** Mac, Windows, or Linux. 8GB of RAM is the bare minimum; 16GB or more is much better.
*   **Ollama:** Free, open-source software to run models locally. ([ollama.com](https://ollama.com))
*   **Cost:** $0. 

---

### Step-by-Step Guide

**Step 1: Install Ollama**
1. Go to [ollama.com](https://ollama.com).
2. Download the installer for your operating system.
3. Run the installer just like any normal app. 

**Step 2: Open Your Terminal**
*   **Mac:** Press `Command + Space`, type "Terminal", and hit Enter.
*   **Windows:** Press the Windows key, type "cmd", and open Command Prompt.

**Step 3: Download a Model**
Type this exact command and hit Enter to grab Llama 3:
```bash
ollama run llama3
```
*Note: The download will take a few minutes depending on your internet speed. Llama 3 is about 4.7GB.*

**Step 4: Chat Locally**
Once the download finishes, your terminal will turn into a chat prompt. Type a message and hit Enter:
```text
> Hello! Write a one-sentence email to a client.
```
Your computer generates the response offline. No cloud, no internet required. Type `/bye` to exit.

**Step 5: Connect a Chat Interface (Optional)**
The terminal works great, but if you want a ChatGPT-style window:
1. Install **Open WebUI** (free on GitHub) or use any app that connects to local Ollama endpoints.
2. Point it to `http://localhost:11434`.

---

### Common Mistakes & Fixes

*   **Mistake:** Your computer freezes or runs extremely slow.
    *   **Fix:** You tried to run a model that is too big for your hardware. Switch to a smaller model. Type `ollama run phi3` instead.
*   **Mistake:** The terminal says "command not found" after installing Ollama.
    *   **Fix:** Close your terminal window completely and open a brand-new one so it can load the new software paths.

---

Want more practical builds like this? Follow @letagentswork.