# Build Your First Google AI Agent (Free Guide)
Get a working digital employee in under 30 minutes - no coding required.

## What You Need
**Required:**
- Google Workspace account (free) or personal Gmail (works but limited)
- Access to Google Cloud Console (free tier available)
- Vertex AI Agent Builder access (free to explore)

**Costs:**
- Free tier covers basic agent testing
- Advanced features require paid Vertex AI ($0.10-0.50/hour typically)
- Check pricing at cloud.google.com/vertex-ai/pricing

**Check your access:** Go to console.cloud.google.com/vertex-ai → Agents tab. If you don't see it, enable Vertex AI API.

## Step-by-Step Setup

1. **Enable Vertex AI**
   - Go to console.cloud.google.com
   - Navigate to Vertex AI → Agent Builder
   - Click "Create agent"

2. **Create Basic Agent**
   - Name: "SupportHelper"
   - Language: English
   - Region: us-central1
   - Leave other defaults

3. **Add Your First Tool**
   - Click "Add tool" → "Built-in: Text response"
   - Copy this prompt exactly:
   ```
   You are a friendly customer support agent. 
   Always respond with helpful, concise answers.
   Never say "I don't know" - instead ask clarifying questions.
   ```

4. **Test Your Agent**
   - Click "Test agent" in top right
   - Try these prompts:
   - "What are your business hours?"
   - "How do I reset my password?"
   - "Do you offer refunds?"

5. **Add Email Handling**
   - Add tool: "Built-in: Gmail"
   - Grant permissions when prompted
   - Set trigger: "When new email arrives"
   - Filter: from:customers@yourcompany.com
   - Action: "Label as 'Needs Review'"

6. **Save and Deploy**
   - Click "Deploy" (free for basic agents)
   - Copy your agent endpoint URL
   - Test with curl or Postman

## Common Mistakes & Fixes

**Mistake:** "Permission denied" errors
- Fix: Enable these APIs in Google Cloud Console:
  - Vertex AI API
  - Cloud Run API
  - Secret Manager API

**Mistake:** Agent gives generic answers
- Fix: Use the detailed prompt template above, not generic ones

**Mistake:** Email tool doesn't work
- Fix: Check Gmail permissions in cloud.google.com/apis -> Credentials

**Mistake:** "Quota exceeded" during testing
- Fix: Wait 24 hours or upgrade to paid plan temporarily

## Next Step
Follow @letagentswork for weekly agent building tips and real use cases.