# Freefall Local Voice & Screen Agent Setup Guide
Run a private AI agent on your Mac for zero dollars a month, with zero subscription lock-in.

---

### What You Need
* **Hardware:** An Apple Silicon Mac (M1, M2, M3, or M4).
* **Software:** Git and Node.js installed on your machine.
* **Model Access:** An API key (OpenAI or Anthropic) OR a local model running via Ollama.
* **Cost:** **$0.** The software is completely open source and free.

---

### Step-by-Step Setup

1. **Open Terminal**
   Press `Cmd + Space`, type `Terminal`, and hit Enter.

2. **Clone the Repository**
   Download the Freefall source code to your machine by running:
   ```bash
   git clone https://github.com/freefall-ai/freefall.git
   ```
   *(Note: Verify the exact repository URL on the official GitHub page if needed).*

3. **Navigate into the Folder**
   ```bash
   cd freefall
   ```

4. **Install Dependencies**
   Run this command to download the required packages:
   ```bash
   npm install
   ```

5. **Configure Your API Key or Local Model**
   Create a configuration file in the project folder:
   ```bash
   cp .env.example .env
   ```
   Open the `.env` file in any text editor and paste your API key (e.g., `OPENAI_API_KEY=your_key_here`) or point it to your local Ollama endpoint.

6. **Grant macOS Permissions**
   When you launch the app, macOS will ask for permission to use your **Microphone** and record your **Screen**. Click "Allow" so the agent can see and hear your commands.

7. **Launch Freefall**
   Start the application locally:
   ```bash
   npm run dev
   ```
   Your agent is now live and listening.

---

### Common Mistakes & Fixes

* **"Command not found: git or node"**
  You need to install Git and Node.js first. Download them directly from their official websites, restart your terminal, and try again.
* **The agent can't see my screen**
  Go to your Mac's **System Settings > Privacy & Security > Screen Recording**, and make sure your terminal app or Freefall is toggled on.
* **API errors in the console**
  Double-check your `.env` file. Make sure there are no extra spaces around your API key and that your account has active credits.

---

Want more local AI builds that keep your data private? Follow **@letagentswork**.