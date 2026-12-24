# Automated Product Backgrounds in n8n
Get custom, branded product backgrounds with one click—no Photoshop required.

## What You Need
* **Google Drive:** Free account. This is where you drop your raw product photos.
* **n8n:** Free to self-host or use via cloud trial. This is your automation engine.
* **OpenAI API Account:** Pay-as-you-go. It costs fractions of a cent per image. 
* *Total cost:* Effectively free to build and test.

## Step-by-Step Guide

1. **Make a Drop Folder**
   Open Google Drive and create a new folder named `Product Drop Zone`. Drop your raw product image here.

2. **Set Up the n8n Trigger**
   Open n8n and create a new workflow. Add a **Google Drive Trigger** node. Set the event to `File Created` and select your `Product Drop Zone` folder.

3. **Add a Wait Buffer**
   Add a **Wait** node set to 5 seconds right after the trigger. This stops n8n from running before your image finishes uploading.

4. **Connect OpenAI**
   Add an **OpenAI** node. Connect it to your trigger. Set the resource to `Image` and the operation to `Generate`. 

5. **Apply Your Brand Prompt**
   In the prompt field, paste your style guide. Use a prompt like this:
   > Place the provided product into a clean, minimalist studio setting with soft natural lighting and neutral beige tones. Keep the central product completely unchanged. 

6. **Save the Final Image**
   Add a final **Google Drive** node set to `Upload File`. Map the binary output from the OpenAI node into a new folder called `Ready For Campaign`.

## Common Mistakes and Fixes
* **Mistake:** n8n fails because it can't find the file immediately.
* **Fix:** You forgot the Wait node. Google Drive needs a few seconds to finish processing uploads before n8n can read them.
* **Mistake:** OpenAI alters the look of your actual product.
* **Fix:** Strengthen your prompt. Always include explicit instructions like "Keep the product exactly as provided, only modify the background."

Want more practical automations that actually save you time? Follow @letagentswork.