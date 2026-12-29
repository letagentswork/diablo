"""Command line for Diablo.

    python -m diablo setup-meta          swap the Explorer token for long-lived tokens
    python -m diablo research [handles]  pull competitor reels, find outliers
    python -m diablo hooks               extract hooks from new outliers
    python -m diablo plan [--topic T]    pick today's topic
    python -m diablo script REEL_ID      write + fact-check a script and its guide
    python -m diablo daily [--topic T]   run all of the above in order
    python -m diablo status              what's in the database
    python -m diablo show REEL_ID        print one reel's plan, script and fact-check
    python -m diablo run-daily [--topic T]   scheduled 06:00 job: make a reel, send it on Telegram
    python -m diablo hourly              scheduled hourly job: taps, commands, posting, trials
    python -m diablo setup-telegram      one-time: long-lived Meta tokens DM'd to you
    python -m diablo orbit-sheet-telegram [--seed N]   mascot sheet sent to Telegram
    python -m diablo render REEL_ID      make the video: frames, voice, captions, cover
    python -m diablo orbit-sheet [--seed N]   4 reference images of the mascot
    python -m diablo variants REEL_ID    write new hooks for a reel (trial-reel test)
    python -m diablo post-trial VARIANT_ID VIDEO   post a rendered variant as a trial reel
    python -m diablo trial-results REEL_ID [--force]   compare the trials and keep the lesson
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from . import ceo, meta
from .agents import hooks, hooktest, research, script, strategy


# Which chat a job's messages go to (owner, 21 Dec: Studio = reels/content, Sales = clients). Others: main.
JOB_CHAT = {**dict.fromkeys(("daily", "run-daily", "approve", "reject", "approve-later", "render", "variants", "post-trial",
                             "hooktest", "trial-results", "make-next", "style-test", "voices", "reel-lab", "longform",
                             "crosspost-retry", "watch"), "studio"),
            **dict.fromkeys(("coldmail", "leads", "client-room", "agency-run", "linkedin"), "sales")}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="diablo", description="Diablo, CEO agent of Let Agents Work")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup-meta")
    r = sub.add_parser("research"); r.add_argument("handles", nargs="*")
    sub.add_parser("hooks")
    pl = sub.add_parser("plan"); pl.add_argument("--topic")
    sc = sub.add_parser("script"); sc.add_argument("reel_id", type=int)
    d = sub.add_parser("daily"); d.add_argument("--topic"); d.add_argument("--skip-research", action="store_true")
    sub.add_parser("status")
    sh = sub.add_parser("show"); sh.add_argument("reel_id", type=int)
    rd = sub.add_parser("run-daily"); rd.add_argument("--topic")
    sub.add_parser("hourly")
    sub.add_parser("telegram-check")
    sub.add_parser("meta-check")
    sub.add_parser("calendar")
    sub.add_parser("telegram-test")
    sub.add_parser("sheet-sync")
    sub.add_parser("listen")
    sub.add_parser("legal-pages")
    sub.add_parser("drive-pdfs")
    sub.add_parser("backup-brain")  # start FreeLLMAPI beside this job (needs the FREELLMAPI_KEYS secret)
    sec = sub.add_parser("security-scan"); sec.add_argument("--topic", default="repo")  # Strix: repo or one of your sites
    sub.add_parser("selftest")  # a pretend lead, email and reel through the real code (sealed copy, sends nothing)
    sub.add_parser("relay-setup")  # instant Telegram taps via a free Cloudflare Worker
    sub.add_parser("relay-off")    # back to reading Telegram every 2 hours
    sub.add_parser("tap")          # handle new taps/messages right now (started by the relay)
    sub.add_parser("site-files")  # sitemap, robots.txt, blog index and the Search Console verification file
    sub.add_parser("longform")  # Veyron: render the next chapters of this week's long video
    sg = sub.add_parser("segment"); sg.add_argument("--topic", required=True, help="video file path")  # Veyron: cut list
    sub.add_parser("team")      # run every team agent once + send the approvals digest
    sub.add_parser("health")    # Valkyrie's full check-up to Telegram
    sub.add_parser("crosspost-retry")  # owner-approved: retry failed Facebook/Threads/Bluesky cross-posts
    sub.add_parser("make-next")        # make the next queued reel now (started by /make and reel builds)
    sub.add_parser("backlog")          # what Diablo noted for Claude Code (things that need real coding)
    sub.add_parser("pa-test")          # push the PA brief to the Worker and print the facts it got
    sub.add_parser("gmail-check")      # read-only: prove the Drive + Gmail login (GOOGLE_REFRESH_TOKEN) works
    cc = sub.add_parser("comments-check"); cc.add_argument("--topic", required=True, help="reel id")
    yt = sub.add_parser("youtube"); yt.add_argument("--topic", required=True, help="reel id")
    ap = sub.add_parser("approve"); ap.add_argument("--topic", required=True, help="reel id")
    rj = sub.add_parser("reject"); rj.add_argument("--topic", required=True, help="reel ids, e.g. 20,24")
    al = sub.add_parser("approve-later"); al.add_argument("--topic", required=True, help="reel ids, e.g. 7,8")
    fp = sub.add_parser("fix-prompt"); fp.add_argument("--topic", required=True, help="engineer job id")
    ff = sub.add_parser("fix-finish"); ff.add_argument("--topic", required=True, help="engineer job id")
    sub.add_parser("engineer-audit")
    ht = sub.add_parser("hooktest"); ht.add_argument("--topic", required=True, help="parent reel id, or 'offer'")
    ds = sub.add_parser("dirsub"); ds.add_argument("--topic", default="", help="queue | (run now)")
    pp = sub.add_parser("paper"); pp.add_argument("--topic", default="", help="backtest | tick | (scorecard)")
    llm_cmd = sub.add_parser("local-llm", help="Disk-streaming local LLM runner (GGUF via llama-cpp-python)")
    llm_cmd.add_argument("--topic", default="list", help="list | recommend [task] | load <model> | chat <model> <prompt>")
    sub.add_parser("qc", help="Huracan checks reels and LinkedIn drafts already waiting to go public")
    lk = sub.add_parser("linkedin"); lk.add_argument("--topic", default="", help="plan | prospects | (tick)")
    cm = sub.add_parser("coldmail"); cm.add_argument("--topic", default="", help="find [company] | (tick)")
    ld = sub.add_parser("leads"); ld.add_argument("--topic", default="Tirupati", help="city [100] [: types]")
    stt = sub.add_parser("style-test"); stt.add_argument("--topic", default="", help="reel id, or a series id (repo) for a fresh sample of that series in its new look")
    vc = sub.add_parser("voices"); vc.add_argument("--topic", default="", help="which voices, e.g. gemini")
    sub.add_parser("company-check")
    sub.add_parser("agency-run")
    crm = sub.add_parser("client-room"); crm.add_argument("--topic", required=True, help="company")  # Offdefault's website agency now: Maps prospecting + demo sites
    wt = sub.add_parser("watch"); wt.add_argument("--topic", required=True, help="a video link: see and hear it")
    br = sub.add_parser("board-report"); br.add_argument("--topic", required=True, help="company id or name")
    cr = sub.add_parser("ceo-run"); cr.add_argument("--topic", required=True, help="company id or name")
    fx = sub.add_parser("fix"); fx.add_argument("--topic", required=True, help="what the engineer should fix or build")
    rl = sub.add_parser("reel-lab"); rl.add_argument("--topic", required=True, help="a reel link to dissect")
    sub.add_parser("setup-telegram")
    ot = sub.add_parser("orbit-sheet-telegram"); ot.add_argument("--seed", type=int, default=4242)
    rf = sub.add_parser("refs"); rf.add_argument("--topic", default="")
    rn = sub.add_parser("render"); rn.add_argument("reel_id", type=int)
    osh = sub.add_parser("orbit-sheet"); osh.add_argument("--seed", type=int, default=4242)
    va = sub.add_parser("variants"); va.add_argument("reel_id", type=int); va.add_argument("-n", type=int)
    pt = sub.add_parser("post-trial"); pt.add_argument("variant_id", type=int); pt.add_argument("video")
    tr = sub.add_parser("trial-results"); tr.add_argument("reel_id", type=int); tr.add_argument("--force", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(name)s: %(message)s")

    from . import telegram as _tg

    _tg.use(JOB_CHAT.get(args.cmd))
    if args.cmd == "setup-meta":
        out = meta.setup_tokens()
    elif args.cmd == "research":
        found = research.run(args.handles or None)
        out = {"outliers": [{"user": o["username"], "x": o["multiplier"], "url": o.get("permalink")} for o in found]}
    elif args.cmd == "hooks":
        out = {"hooks_saved": hooks.run()}
    elif args.cmd == "plan":
        out = {"reel_id": strategy.run(manual_topic=args.topic)}
    elif args.cmd == "script":
        out = script.write(args.reel_id)
    elif args.cmd == "daily":
        out = ceo.daily(topic=args.topic, skip_research=args.skip_research)
    elif args.cmd == "status":
        out = ceo.status()
    elif args.cmd == "run-daily":
        out = ceo.run_daily(topic=args.topic or None)
    elif args.cmd == "approve":
        out = ceo.approve_and_post(int(args.topic))
    elif args.cmd == "reject":  # owner's word in chat (e.g. QC found errors): same as tapping Reject, extras too
        from .db import connect
        from .production import carousel

        ids = [int(x) for x in args.topic.replace(" ", "").split(",") if x]
        for rid in ids:
            ceo._handle_action({"type": "reject", "reel_id": rid}, [])
        with connect() as db:
            extras = [r[0] for r in db.execute(
                f"SELECT id FROM extras WHERE status IN ('awaiting_approval','approved','rendered') AND reel_id IN "
                f"({','.join('?' * len(ids))})", ids)]
        for xid in extras:
            carousel.on_action("xreject", xid)
        out = {"rejected": ids, "extras": len(extras)}
    elif args.cmd == "approve-later":  # approved by the owner; each posts at its calendar slot
        from .db import connect, now
        ids = [int(x) for x in args.topic.replace(" ", "").split(",") if x]
        with connect() as db:
            for rid in ids:
                db.execute("UPDATE reels SET status='approved', updated_at=? WHERE id=? AND status='awaiting_approval'", (now(), rid))
            extras = [r[0] for r in db.execute(
                f"SELECT id FROM extras WHERE status='awaiting_approval' AND reel_id IN ({','.join('?' * len(ids))})", ids)]
        from .production import carousel
        for xid in extras:  # their stories and carousels too, each at its calendar slot
            carousel.on_action("xapprove", xid)
            ceo._schedule_extra(xid)
        out = {"approved": ids, "extras": extras}
    elif args.cmd == "youtube":
        out = {"yt_video_id": ceo._post_youtube(int(args.topic))}
    elif args.cmd == "comments-check":
        from . import meta
        from .db import connect
        with connect() as db:
            mid = db.execute("SELECT ig_media_id FROM reels WHERE id=?", (int(args.topic),)).fetchone()[0]
        info = meta.get(mid, {"fields": "comments_count,like_count,permalink,timestamp"})
        raw = meta.get(f"{mid}/comments", {"fields": "id,text,username,timestamp,from,hidden", "limit": 50})
        out = {"media": info, "comments_returned": len(raw.get("data", [])),
               "comments": [{"user": c.get("username"), "text": c.get("text"), "hidden": c.get("hidden")} for c in raw.get("data", [])]}
    elif args.cmd == "backup-brain":
        from . import backup_brain
        out = backup_brain.up()
    elif args.cmd == "security-scan":
        from . import security
        out = security.scan(getattr(args, "topic", None) or "repo")
    elif args.cmd == "selftest":
        from . import selftest
        got = selftest.run()
        print(f"Self-test: {len(got['ok'])} steps work, {len(got['failed'])} fail", *(f["step"] for f in got["failed"]), sep="\n- ")
        out = {"status": "failed" if got["failed"] else "ok"}
    elif args.cmd == "relay-setup":
        from . import relay, telegram
        out = relay.setup()
        if out.get("status") == "on":
            telegram.send("⚡ Instant taps are on: your buttons now work within about a minute.")
    elif args.cmd == "relay-off":
        from . import relay
        out = relay.off()
    elif args.cmd == "tap":
        done: list[str] = []
        for a in __import__("diablo.telegram", fromlist=["poll"]).poll():
            ceo.handle_action(a, done)
        out = {"handled": done}
    elif args.cmd == "site-files":
        from .growth import seo
        seo.rebuild_site_files()
        out = {"site_files": "published"}
    elif args.cmd == "longform":
        from .growth import veyron
        r = veyron._active()
        out = {"longform": veyron.produce(r["id"], 50) if r and r["status"] == "producing" else "idle"}
    elif args.cmd == "segment":
        from pathlib import Path

        from .growth.veyron_parts import segmenter
        out = {"segment": segmenter.run(Path(args.topic))}
    elif args.cmd == "team":
        from . import team, telegram
        out = {"tick": team.tick_all(), "digest_items": team.send_digest(force=True)}
        telegram.send("👥 Team check-in\n" + "\n".join(team.morning_lines()))
    elif args.cmd == "gmail-check":
        from . import telegram
        from .money import affdesk
        msg = affdesk.gmail_check()
        out = {"gmail_check": msg}
        telegram.send(msg)
    elif args.cmd == "crosspost-retry":
        from . import telegram
        from .growth import chiron
        lines = chiron.retry_failed()
        out = {"crosspost_retry": lines}
        telegram.send("🔁 Cross-post retry\n" + ("\n".join(lines) or "Nothing was waiting."))
    elif args.cmd == "health":
        from . import telegram
        from .agents import valkyrie
        valkyrie.tick()
        text = valkyrie.command("health", "")
        telegram.send(text[:4000])
        out = {"health": text}
    elif args.cmd == "drive-pdfs":
        from .db import connect
        from .publish import drive, guides
        with connect() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM reels WHERE guide_path IS NOT NULL AND parent_id IS NULL ORDER BY id")]
        out = {"files": {}}
        for rid in ids:
            try:
                out["files"][rid] = drive.upload_pdf(rid)["view_url"]
                guides.publish(rid)
            except Exception as e:
                out["files"][rid] = f"failed: {e}"
        out["folder"] = drive.folder_url()
    elif args.cmd == "legal-pages":
        from .publish import guides
        out = guides.publish_legal()
    elif args.cmd == "listen":
        out = ceo.listen(8)
    elif args.cmd == "sheet-sync":
        from .publish import sheets
        out = {"tabs": sheets.sync(), "url": sheets.url()}
    elif args.cmd == "telegram-test":
        from . import telegram
        out = telegram.send("🧪 Test: tap the button. Diablo will confirm within 2 hours, or right away if I run the check.",
                            buttons=[[("👆 Tap me", "ping:1")]])
        out = {"sent": True}
    elif args.cmd == "calendar":
        from .agents import planner
        ceo._ensure_calendar()
        local = ceo._local_now()
        telegram_text = planner.week_text()
        from . import telegram
        telegram.send(telegram_text)
        out = {"slots_this_month": len(planner.month_slots(local.year, local.month))}
    elif args.cmd == "meta-check":
        from . import meta
        out = meta.diagnose()
    elif args.cmd == "telegram-check":
        from . import telegram
        out = telegram.diagnose()
    elif args.cmd == "hourly":
        out = ceo.hourly()
    elif args.cmd == "setup-telegram":
        out = ceo.setup_via_telegram()
    elif args.cmd == "orbit-sheet-telegram":
        out = {"images": ceo.orbit_sheet_via_telegram(args.seed)}
    elif args.cmd == "refs":
        from .tools import refs
        out = refs.run(args.topic)
    elif args.cmd == "render":
        from .production.produce import produce
        out = produce(args.reel_id)
    elif args.cmd == "orbit-sheet":
        from .production.images import orbit_sheet
        out = {"images": orbit_sheet(args.seed)}
    elif args.cmd == "variants":
        out = {"variant_ids": hooktest.plan_variants(args.reel_id, args.n)}
    elif args.cmd == "post-trial":
        out = {"ig_media_id": hooktest.post_trial(args.variant_id, args.video)}
    elif args.cmd == "hooktest":
        out = (hooktest.tick(force=True) if args.topic.strip() == "offer" else hooktest.run(int(args.topic)))
    elif args.cmd == "trial-results":
        out = hooktest.evaluate(args.reel_id, force=args.force)
    elif args.cmd == "make-next":
        out = {"made": ceo.make_next()}
    elif args.cmd == "fix-prompt":
        from . import engineer
        print(engineer.prompt(int(args.topic)))
        import os
        from pathlib import Path

        out_repo = os.environ.get("FIX_REPO_FILE")  # a company repo: written to a file, never to the public log
        if out_repo:
            Path(out_repo).write_text((engineer.get(int(args.topic)) or {}).get("repo", ""), encoding="utf-8")
            Path(out_repo).with_name("coder.txt").write_text(engineer.coder_for(int(args.topic)), encoding="utf-8")
        return
    elif args.cmd == "fix-finish":
        import os

        from . import engineer
        files = [f for f in os.environ.get("FIX_FILES", "").split(",") if f]
        out = {"engineer": engineer.finish(int(args.topic), os.environ.get("FIX_BRANCH", ""), files,
                                           int(os.environ.get("FIX_LINES") or 0), os.environ.get("TESTS_OK") == "1",
                                           os.environ.get("FIX_SUMMARY", ""))}
    elif args.cmd == "fix":
        from . import engineer
        t = args.topic.strip()
        out = ({"cancelled": [n for n in t.split()[1:] if n.isdigit() and engineer.cancel(int(n))]}
               if t.lower().startswith("cancel ")
               else {"job": engineer.queue(t, "owner")})
    elif args.cmd == "watch":  # claude-video: key frames + speech -> what's in the video
        import tempfile
        from pathlib import Path as _P

        from . import reel_lab, watch
        with tempfile.TemporaryDirectory() as tmp:
            vid = reel_lab.fetch_link(args.topic, _P(tmp))
            out = {"frames": len(watch.frames(vid)) if vid else 0,
                   "seen": watch.see(vid, 'Describe this video. JSON: {"summary": "...", "on_screen_text": "...", '
                                          '"what_is_said": "...", "how_it_is_made": "..."}') if vid else "couldn't download"}
    elif args.cmd == "client-room":
        from . import client_room, companies
        c = companies.find(args.topic)
        out = {"client_room": (lambda r: {"top": [t["name"] for t in r["top"]], "leads": r["leads"]})(client_room.run(c)) if c else "unknown"}
    elif args.cmd == "agency-run":
        from . import website_agency
        out = {"agency": website_agency.tick(force=True), "leads": len(website_agency.leads())}
    elif args.cmd == "company-check":  # can Diablo read each company's repos (COMPANY_GH_TOKEN)? refreshes context
        from . import companies
        out = {"code_access": companies.code_access(), "repos": {}}
        for c in companies.all():
            for r in c.get("repos") or []:
                out["repos"][r] = "ok" if not companies._repo(r).startswith(f"{r}: can") else companies._repo(r)[:120]
            if c.get("repos"):
                with __import__("diablo.db", fromlist=["db"]).connect() as conn:
                    conn.execute("DELETE FROM kv WHERE key=?", (f"company_ctx:{c['id']}",))
    elif args.cmd == "board-report":  # a company's monthly board report now (normally on the 1st)
        from . import board, companies
        c = companies.find(args.topic)
        out = {"board": board.report(c) if c else "unknown company"}
    elif args.cmd == "ceo-run":  # a company's CEO reports now (normally daily from 09:00 IST)
        from . import companies, officers
        c = companies.find(args.topic)
        out = {"ceo": "unknown company"}
        if c:
            day = companies._local_now().date().isoformat()
            officers.seed(c["id"])
            ran = [officers.run(c, r, day) for r in officers.active(c["id"])]
            ran += [officers.run_specialist(c, k, j) for k, j in officers.queued_jobs(c["id"])]
            out = {"officers": ran, "ceo": companies.run_ceo(c, day)}
    elif args.cmd == "leads":  # lead names/phones go to Telegram only, never the public log
        from . import leadlist, outreach
        nxt, _, city = args.topic.partition(" ")
        out = {"leads": (outreach.serve(city) or "served") if nxt == "next" else leadlist.run(args.topic)}
    elif args.cmd == "dirsub":
        from .money import dirsub
        out = {"dirsub": dirsub.queue() if args.topic == "queue" else dirsub.run()}
    elif args.cmd == "paper":
        from . import paperlab
        out = {"paper": paperlab.run(args.topic)}
    elif args.cmd == "local-llm":
        from . import local_llm
        parts = args.topic.split()
        if parts[0] == "list":
            models = local_llm.list_local_models()
            out = {"models": models}
        elif parts[0] == "recommend":
            task = parts[1] if len(parts) > 1 else "general"
            out = {"recommendations": local_llm.recommend_models_for_task(task)}
        elif parts[0] == "load":
            if len(parts) < 2:
                out = {"error": "Usage: local-llm load <model_name_or_path>"}
            else:
                model_name = " ".join(parts[1:])
                try:
                    runner = local_llm.load_model(model_name)
                    out = {"loaded": model_name, "model_path": str(runner.model_path)}
                except Exception as e:
                    out = {"error": str(e)}
        elif parts[0] == "chat":
            if len(parts) < 3:
                out = {"error": "Usage: local-llm chat <model> <prompt>"}
            else:
                model_name = parts[1]
                prompt = " ".join(parts[2:])
                try:
                    runner = local_llm.load_model(model_name)
                    response = runner.chat([{"role": "user", "content": prompt}], max_tokens=256)
                    out = {"model": model_name, "prompt": prompt, "response": response}
                except Exception as e:
                    out = {"error": str(e)}
        else:
            out = {"error": f"Unknown local-llm command: {parts[0]}. Use: list, recommend [task], load <model>, chat <model> <prompt>"}
    elif args.cmd == "qc":
        from . import qc

        out = {"qc": qc.audit()}
    elif args.cmd == "linkedin":  # drafts and prospects go to Telegram only, never the public log
        from . import linkedin
        out = {"linkedin": linkedin.run(args.topic)[:80]}
    elif args.cmd == "coldmail":  # drafts go to Telegram only, never the public log
        from . import coldmail
        out = {"coldmail": coldmail.run(args.topic)[:80]}
    elif args.cmd == "style-test":
        from .production import style_test
        out = {"style_test": style_test.run(args.topic)}
    elif args.cmd == "voices":
        from . import telegram, voices
        msg = voices.send_samples(args.topic)
        telegram.send(msg)
        out = {"voices": msg}
    elif args.cmd == "engineer-audit":
        from . import engineer
        out = {"found": engineer.audit(), "jobs": engineer.jobs()[-10:]}
    elif args.cmd == "reel-lab":
        from . import reel_lab
        out = {"reel_lab": reel_lab.start(url=args.topic.strip())}
    elif args.cmd == "backlog":
        from . import strategist
        out = {"claude_code_backlog": strategist.backlog()}
    elif args.cmd == "pa-test":
        from . import llm, pa, relay
        out = {"free_brains": llm.probe(), "brief_pushed": relay.push_brief(), "facts": pa._facts()}
        try:
            out["brains"] = relay._post("/debug", {}, timeout=100)
        except Exception as e:  # noqa: BLE001
            out["brains"] = {"error": str(e)[:300]}
        # 1) the chat brain answers for real (the owner sees this reply on Telegram)
        out["chat"] = relay.chat("(System check from Claude Code) Introduce yourself to me in two sentences, then "
                                 "tell me the single most urgent thing in Tempest right now.")
        # 2) reel lab dry run: Gemini watches a generated 4-second clip (nothing is sent)
        try:
            import subprocess
            import tempfile
            from pathlib import Path

            from . import reel_lab
            clip = Path(tempfile.mkdtemp()) / "test.mp4"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=4:size=360x640:rate=15",
                            "-vf", "drawtext=text='3 AI agents for vets':fontsize=28:x=20:y=60:fontcolor=white",
                            "-pix_fmt", "yuv420p", str(clip)], check=True, timeout=120)
            lab = reel_lab.analyse(clip, "system test clip")
            out["reel_lab"] = {"ok": bool(lab.get("summary")), "summary": lab.get("summary"), "questions": lab.get("questions")}
        except Exception as e:  # noqa: BLE001
            out["reel_lab"] = {"ok": False, "error": str(e)[:300]}
    else:
        out = ceo.show_reel(args.reel_id)
    if args.cmd not in ("relay-off", "backlog"):
        from . import relay
        relay.push_brief()  # Diablo's chat brain and the HQ page always see the latest picture
    _show(args.cmd, out)
    return 0


def _show(cmd: str, out) -> None:
    """Print the result. On the public repo (DIABLO_PUBLIC_LOGS=1) run logs are world-readable, so only a short
    outline is printed; the full result is kept in the locked memory (kv last_out:<cmd>)."""
    import os

    full = json.dumps(out, indent=2, ensure_ascii=False, default=str)
    if os.environ.get("DIABLO_PUBLIC_LOGS") != "1":
        print(full)
        return
    try:
        from . import db
        with db.connect() as conn:
            db.kv_set(conn, f"last_out:{cmd}", full[:200000])
    except Exception:  # noqa: BLE001
        pass
    if isinstance(out, dict):
        print(json.dumps({k: (v if isinstance(v, (bool, int, float)) or v is None else type(v).__name__)
                          for k, v in out.items()}))
    else:
        print(type(out).__name__)


if __name__ == "__main__":
    sys.exit(main())
