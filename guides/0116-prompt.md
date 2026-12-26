# Generate Photorealistic AI UGC Video Locally
Turn text prompts into raw, phone-shot video content for zero software subscription costs.

## What You Need
* **Tools:** Git, a terminal, and an AI agent runner (like Open Interpreter or Claude Engineer).
* **Accounts:** GitHub (free).
* **Cost:** 
  * Software: $0 (Open-source repository).
  * Compute: Free if running locally on a compatible GPU, or cloud GPU costs apply if using a remote instance. Check your hardware specs against the model requirements.

## Step-by-Step Guide

### 1. Download the Agent Skill
Open your terminal and clone the repository to your local machine:
```bash
git clone https://github.com/ESRHENG/ai-ugc-realism-skill.git
```
Navigate into the new folder:
```bash
cd ai-ugc-realism-skill
```

### 2. Install Dependencies
Check the `README.md` file in the folder for exact dependency requirements. Typically, you will run:
```bash
pip install -r requirements.txt
```

### 3. Configure Your Parameters
Open your AI agent runner and load the skill. Point the agent to the configuration file to set your phone-shot parameters (such as aspect ratio, natural lighting simulation, and handheld camera jitter).

### 4. Run the Prompt
Type your product details directly into the command line using this structure:
```text
/run-skill ugc-realism --product "Your Product Name" --benefit "Core benefit in one sentence" --tone "Casual, conversational"
```

### 5. Render Your Video
Let the local framework generate the frames. The script formats your product details to sound like a normal person talking directly to a smartphone camera. Export the final file and drop it straight into your social media scheduler.

## Common Mistakes & Fixes

* **Mistake:** The video looks too cinematic or polished.
  * **Fix:** Remove words like "4K", "cinematic", or "studio lighting" from your product description. Add tags specifying "handheld phone camera" and "natural lighting."
* **Mistake:** Terminal throws a missing package error.
  * **Fix:** Ensure your Python environment is up to date and re-run `pip install -r requirements.txt`. Check the GitHub issues page if errors persist.

***

Want to build more practical workflows? Follow **@letagentswork** for weekly open-source agent setups.