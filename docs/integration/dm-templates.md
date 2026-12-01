# DM and reply templates: pick your favorites

The engagement module picks one template at random each time and never uses the same one twice in a
row. Placeholders: `{keyword}` (e.g. GRADE), `{url}` (guide link), `{name}` (their Instagram
username; it's left out cleanly if unknown). When a guide link exists, templates with `{url}` are
preferred; when it doesn't, those are skipped.

**How to choose:** reply with the numbers you like (e.g. "public 1, 4, 7; dm 2, 3, 9 ..."). The
lead copies them into `config/settings.yaml` under `engage.templates` (example at the bottom). Any
list you leave out uses the built-in defaults (marked ★).

Rules we kept to: short, a little funny, at most one emoji, no "🔥 LIMITED 🔥" hype, no promises the
bot can't keep. Every `dm_with_link` asks them to reply **PDF**, because their reply is what lets us
send a second message (Meta allows one private reply per comment, then a 24h window once they
answer). Any reply works, not only the word PDF.

## public_reply (public comment reply after the DM went out)

1. ★ Sent! Check your DMs 📩
2. ★ Orbit just slid into your DMs 🦉
3. ★ Done. The agents delivered it to your inbox 📬
4. ★ In your DMs. Go build something 🚀
5. ★ Check your DMs, the guide is waiting ✨
6. ★ Sent. You chill, the guide's in your inbox 🙌
7. Your DMs just got smarter 📩
8. Delivered. No human was harmed in the sending of this DM 🤖
9. Orbit says: check your inbox 🦉
10. On its way. The agents never sleep, apparently 📬
11. DM'd you the {keyword} guide ✨
12. Inbox, now. Thank us later 🙌

## dm_with_link (the private reply: one message per comment)

1. ★ Hey {name}! Here's your {keyword} guide 👇 {url} Want the printable version? Reply PDF and I'll send it 🦉
2. ★ {keyword} guide, as promised 📬 {url} Reply PDF if you want a copy to save or print.
3. ★ Orbit here 🦉 your {keyword} guide just landed: {url} Reply PDF and I'll drop the printable version too.
4. ★ You asked, the agents delivered 🤖 {url} P.S. reply PDF for the offline version.
5. ★ Here you go {name} 👇 {url} One step, zero effort: reply PDF and the printable guide is yours.
6. Your {keyword} guide is ready, no assembly required: {url} Reply PDF to get it as a file.
7. Fresh from the agent factory 🏭 {url} Say PDF and I'll send the printable one.
8. {name}, the {keyword} guide: {url} If you're a "print it and highlight it" person, reply PDF 📎
9. Guide unlocked 🔓 {url} Want it offline? Just reply PDF.
10. Here's the full {keyword} walkthrough 👇 {url} Reply PDF and Orbit will hand-deliver a printable copy 🦉
11. Done is better than perfect, and this guide is both: {url} Reply PDF for the file version.
12. Your future self says thanks 🙌 {url} (Reply PDF and I'll send it as a printable file.)

(In settings, write line breaks as `\n`, e.g. `"... guide 👇\n{url}\n\nReply PDF ..."`.)

## pdf_followup (sent right before the PDF file)

1. ★ Here's the printable {keyword} guide 📎 Save it, print it, frame it. Your call.
2. ★ PDF incoming 📎 Orbit packed everything in one file.
3. ★ As promised, the {keyword} guide as a PDF 👇 Questions? Just reply.
4. ★ Your offline copy 📎 The agents did the formatting, you do the building.
5. ★ Fresh PDF for you {name} 📎 Have fun with it.
6. Printable version, hot off the (virtual) press 🖨️
7. Here it is 👇 Works offline, on planes, and in meetings you're pretending to listen in.
8. One PDF, zero fluff 📎
9. Saved you a trip to the browser. Here's the PDF 👇
10. The {keyword} guide, now in file form 📎 Tell me what you build with it.
11. Orbit wrapped it up for you 🦉📎
12. Here's your PDF. Now go let the agents work 🤖

## welcome_dm (first DM from someone who didn't come from a comment)

1. ★ Hey {name}! Orbit here 🦉 Welcome to Let Agents Work. Today's free guide: {url}
2. ★ Welcome {name} 👋 We teach AI agents to do the work so you don't have to. Start here: {url}
3. ★ Hi {name}! You found the lazy-genius corner of Instagram 🦉 Free guide: {url}
4. ★ Hey {name} 👋 Thanks for the message! A real human reads these too. Today's guide: {url}
5. ★ Hey {name}! Thanks for dropping by 🦉 Ask me anything about AI agents, or grab a guide from the link in my bio.
6. Hey {name}! Quick tour: we post AI workflows that save you hours. Newest guide: {url}
7. Welcome aboard {name} 🚀 The agents work, you chill. Here's where to start: {url}
8. Hi {name}! Orbit the owl, at your service 🦉 Today's free guide is here: {url}
9. Hey {name} 👋 Every reel comes with a free step-by-step guide. Here's the latest: {url}
10. Hey {name}! Glad you're here. Drop your question anytime; meanwhile, today's guide: {url}
11. Hi {name}! Fair warning: you might automate half your to-do list here 🤖 Start with {url}
12. Hey {name}! No spam, no courses, just useful AI workflows. Today's: {url}

## ice_breakers (up to 4 buttons shown when someone opens a chat with us; max ~80 characters)

1. ★ Send me today's free guide
2. ★ What do you post about?
3. ★ How do I start with AI agents?
4. Which AI tools are free?
5. Can you automate my boring tasks?
6. Who is Orbit? 🦉

The welcome DM answers whichever button they tap, and it always includes today's guide link.

## Example settings.yaml block

```yaml
engage:
  templates:
    public_reply:
      - "Sent! Check your DMs 📩"
      - "Orbit just slid into your DMs 🦉"
    dm_with_link:
      - "Hey {name}! Here's your {keyword} guide 👇\n{url}\n\nWant the printable version? Reply PDF and I'll send it 🦉"
    pdf_followup:
      - "PDF incoming 📎 Orbit packed everything in one file."
    welcome_dm:
      - "Hey {name}! Orbit here 🦉 Welcome to Let Agents Work. Today's free guide: {url}"
  ice_breakers:
    - "Send me today's free guide"
    - "What do you post about?"
    - "How do I start with AI agents?"
```
