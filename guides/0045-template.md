# Saffron Thali House: The No-SaaS Website Guide
*Build a professional restaurant website without paying monthly software retainers.*

## What You Need
*   **A Code Editor:** Cursor or VS Code (Free)
*   **Code Hosting:** GitHub Account (Free tier)
*   **Web Hosting & Deployment:** Vercel or Netlify (Free tier)
*   **Custom Domain (Optional):** ~$10–$12/year if you want a `.com`. (Free subdomains are provided by Vercel/Netlify).
*   **Total Monthly Cost:** $0

---

## Step-by-Step Build Guide

### Step 1: Download the Template Files
1. Go to our GitHub repository (link sent via DM).
2. Click the green **Code** button and select **Download ZIP**.
3. Unzip the folder on your computer.

### Step 2: Open the Project
1. Open your code editor (Cursor or VS Code).
2. Drag and drop the unzipped folder into the editor.
3. Locate the main file named `index.html`.

### Step 3: Update Your Content with AI
Instead of editing blindly, use your code editor's AI chat or ChatGPT. 
*   **Prompt to copy/paste:** 
    > "Here is my HTML file. Update the restaurant name to 'Saffron Thali House', change the tagline to 'Authentic Indian Flavors', and update the operating hours to Tuesday-Sunday, 11 AM to 10 PM. Keep all styling intact."

### Step 4: Add Your Digital Menu and Reservations
*   **For the menu:** Replace the placeholder text in the menu section with your dishes and prices. Avoid PDFs—keep it as clean text so it loads instantly on phones.
*   **For reservations:** Paste a free booking link (like OpenTable, Resy, or a simple Google Form link) into the reservation button's `href` attribute:
    ```html
    <a href="YOUR_BOOKING_LINK_HERE">Book a Table</a>
    ```

### Step 5: Push to GitHub
1. Create a new repository on your free GitHub account named `saffron-thali`.
2. Upload your project files directly via the GitHub web interface (drag and drop the folder contents) or push via terminal.

### Step 6: Deploy on Vercel
1. Log into [Vercel.com](https://vercel.com) using your GitHub account.
2. Click **Add New** -> **Project**.
3. Import your `saffron-thali` repository.
4. Leave the build settings as default and click **Deploy**.
5. Your site is now live on a free `.vercel.app` domain. 

---

## Common Mistakes & Fixes

*   **Mistake:** The website layout breaks after editing text.
    *   **Fix:** You likely deleted an HTML tag (like `</div>` or `</p>`). Paste your code back into your AI editor and ask: *"Find and fix any unclosed HTML tags in this file."*
*   **Mistake:** Images load very slowly on mobile phones.
    *   **Fix:** Large photo files ruin site speed. Run your restaurant photos through a free compressor like TinyPNG before adding them to your image folder.

---

Want more practical builds like this? Follow **@letagentswork** for weekly guides on building tools without the subscription bloat.