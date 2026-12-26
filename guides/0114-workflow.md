# AI Holiday Website Conversion Upgrade
*Add an interactive product demo to your store for under ₹25k—no agency required.*

## What You Need
*   **Claude (Anthropic):** Free tier works for generating code. (Cost: ₹0)
*   **Shopify (or your current website platform):** To host your store. (Cost: Your existing plan)
*   **Hosting/API budget:** For running the interactive widget during peak holiday traffic. (Cost: Under ₹25,000)

---

## Step-by-Step Guide

### Step 1: Prepare Your Product Data
Make a simple list of 3 to 5 products you want to feature in the holiday demo. Include product names, main benefits, and image links.

### Step 2: Generate the Widget Code in Claude
Open Claude and paste this exact prompt:

> "Act as an expert frontend developer. Write a clean, responsive React component for a holiday product demo widget. Match these brand colors: [Insert your hex codes]. Include space for 3 products: [Insert product names]. The widget must let users click and see an instant interactive preview of the product. Keep the code self-contained and ready to embed."

### Step 3: Test the Preview
Ask Claude to give you the code in a single HTML/JavaScript file if you aren't using a React framework. Open the file in your browser to test it locally. Make sure the buttons work and the styling looks sharp.

### Step 4: Embed It in Your Store
1. Log into your Shopify admin.
2. Go to **Online Store** > **Themes**.
3. Click the three dots and select **Edit Code**.
4. Open the `theme.liquid` file.
5. Paste your widget script right before the closing `</head>` tag and click **Save**.

---

## Common Mistakes & Fixes

*   **Mistake:** The widget looks out of place on mobile.
    *   **Fix:** Go back to Claude and reply: *"Make this component fully mobile-responsive with padding for smaller screens."* Replace the old code with the new output.
*   **Mistake:** The widget throws an error on the live site.
    *   **Fix:** Ensure all image URLs are secure (starting with `https://`) and not broken.

---

Want more practical AI builds like this? Follow **@letagentswork**.