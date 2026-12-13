# Build a Gemini Virtual AI Coworker in Google Workspace  
**Get a hands‑free onboarding assistant that schedules calls and creates briefs – all for free.**

## What you need
| Item | Details | Cost |
|------|---------|------|
| Google Workspace account (any paid tier) | Admin access required | Paid (your existing subscription) |
| Gemini extension (Beta) | Enable in the Admin console | Free during preview |
| Google Calendar | Same account as Workspace | Free |
| Google Forms (for intake) | Simple form to collect client info | Free |
| Optional: Google Drive folder for briefs | Auto‑save generated docs | Free |

## Step‑by‑step setup (no coding)

1. **Enable Gemini in the Admin console**  
   1. Sign in to <https://admin.google.com>.  
   2. Go to **Apps → Google Workspace → Gemini**.  
   3. Toggle **“Enable Gemini for your domain”** to **On**.  
   4. Click **Save**.  

2. **Connect the agent to Calendar & Forms**  
   1. Open **Gemini Settings** (found under **Apps → Gemini**).  
   2. Under **Integrations**, enable **Calendar** and **Forms**.  
   3. Choose the calendar you want the agent to read/write (e.g., *Team Calendar*).  
   4. Select the intake form you created (or create a new one: **Forms → Blank → Add fields**).  

3. **Create the onboarding workflow**  
   1. In Gemini, click **“New Workflow”** → **“Client Onboarding”**.  
   2. Paste the following prompt exactly:  

      ```
      Workflow: Onboard new client
      1. When a new email arrives in inbox with subject “New client”,
         extract sender name, email, and any dates mentioned.
      2. Check my Calendar for the next open 30‑minute slot.
      3. Send a reply confirming the slot and include a Google Meet link.
      4. Pull the client’s answers from the linked Google Form.
      5. Generate a Project Brief in Google Docs with:
         - Client name
         - Project goals (from form)
         - Agreed meeting time
      6. Save the brief to the folder “Client Briefs”.
      7. Attach the brief to the confirmation email.
      ```

   3. Click **“Validate & Save”**.  
   4. Turn the workflow **On**.

4. **Test it**  
   1. Send yourself an email with subject **“New client”** and a brief message.  
   2. Fill out the intake form link you included in the email.  
   3. Wait a few seconds – the agent should reply with a meeting invite and a generated brief attached.  

## Common mistakes & fixes
| Mistake | Why it happens | Fix |
|---------|----------------|-----|
| Agent can’t read email | Gmail API not granted | In Gemini Settings → **Permissions**, enable **Gmail read/write**. |
| No calendar slot found | Wrong calendar selected or calendar set to private | Re‑select the correct calendar and ensure it’s shared with the admin account. |
| Form responses not captured | Form not linked to workflow | In step 2, double‑check the **Form ID** under Integrations. |
| Generated brief is empty | Prompt variables mismatched | Ensure the field names in the form match the placeholders in the prompt (e.g., “Project goals”). |
| Workflow doesn’t trigger | Email filter missing | Add a Gmail filter: **Subject contains “New client” → Apply label “Gemini‑Onboard”** and set the workflow to watch that label. |

## Next step  
Follow **@letagentswork** for more quick AI‑assistant builds.  