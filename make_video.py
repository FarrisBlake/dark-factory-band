#!/usr/bin/env python3
"""Render the rehearsal walkthrough video (slides + captions) with ffmpeg.

Reads the real handoff log (runs/rehearsal-2026-12-12.jsonl) so every
caption quotes an actual event. This is the pre-kickoff rehearsal cut;
the final submission video must additionally include the BAND Desktop
room recording (official disqualifier if missing).
"""
import json
import os
import subprocess
import textwrap

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 720
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BG, FG, ACCENT, MUTED = (13, 17, 23), (230, 237, 243), (88, 166, 255), (139, 148, 158)


def slide(path, title, body_lines, caption):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((60, 48), title, font=ImageFont.truetype(FONT, 40), fill=ACCENT)
    y = 130
    for line in body_lines[:16]:
        d.text((60, y), line[:104], font=ImageFont.truetype(MONO, 21), fill=FG)
        y += 30
    d.rectangle([0, H - 92, W, H], fill=(0, 0, 0))
    cap = textwrap.wrap(caption, 78)[:2]
    for i, line in enumerate(cap):
        f = ImageFont.truetype(FONT_R, 26)
        tw = d.textlength(line, font=f)
        d.text(((W - tw) / 2, H - 80 + i * 34), line, font=f, fill=(255, 255, 255))
    img.save(path)


def main():
    log_path = os.path.join(HERE, "runs", "rehearsal-2026-12-12.jsonl")
    events = [json.loads(ln) for ln in open(log_path) if ln.strip()]
    by = {}
    for e in events:
        by.setdefault(e["event"], e)
    out_dir = os.path.join(HERE, "video-slides")
    os.makedirs(out_dir, exist_ok=True)

    def lines(event, n=14):
        e = by.get(event)
        if not e:
            return ["(not in log)"]
        out = []
        for raw in e["detail"].splitlines():
            out += textwrap.wrap(raw, 100) or [""]
        return out[:n]

    verdict = [e["detail"] for e in events
               if e["event"].endswith("verdict")][-1]
    slides = [
        ("Dark Factory — rehearsal run",
         ["Planner -> Builder -> Checker", "",
          "Three coding-agent seats, generic mandates,",
          "no human steering between brief and verdict.", "",
          "Pre-kickoff rehearsal on a smoke-test job.",
          "Final run happens in BAND Desktop after kick-off."],
         "Dark Factory: a 3-seat agent factory. This is the pre-kickoff rehearsal."),
        ("1. Driver posts the job", lines("job_posted"),
         "One job brief goes in. Nobody steers after this point."),
        ("2. Planner seat", lines("plan_ready"),
         "The planner turns the brief into stages with observable done-criteria."),
        ("3. Builder seat", lines("files_written") + ["", "service/ written by the builder seat"],
         "The builder implements the plan: app, tests, Dockerfile, README."),
        ("4. Checker runs the tests", lines("tests_pass") or lines("tests_fail"),
         "The checker runs the builder's own tests — evidence, not claims."),
        ("5. Checker smoke-tests the service",
         lines("smoke_pass") or lines("smoke_fail"),
         "The service must start clean and answer, no outbound network."),
        ("6. Verdict", textwrap.wrap(verdict, 100)[:14],
         "PASS only when every criterion is met with evidence."),
        ("What ships",
         ["mandates/      generic planner/builder/checker mandates",
          "factory.py     local pipeline, same handoffs",
          "band_seats.py  seats as BAND SDK agents",
          "service/       builder output + Dockerfile",
          "runs/          handoff log (JSON lines)", "",
          "Final submission adds: BAND Desktop room recording + export."],
         "Generic mandates, public repo, container-ready service. See you at kick-off."),
    ]
    list_path = os.path.join(out_dir, "list.txt")
    with open(list_path, "w") as lf:
        for i, (title, body, caption) in enumerate(slides):
            p = os.path.join(out_dir, "%02d.png" % i)
            slide(p, title, body, caption)
            lf.write("file '%s'\nduration 7\n" % p)
        lf.write("file '%s'\n" % os.path.join(out_dir, "%02d.png" % (len(slides) - 1)))
    out = os.path.join(HERE, "demo-rehearsal.mp4")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
                    "-vf", "fps=30,format=yuv420p", "-c:v", "libx264",
                    "-r", "30", out], check=True, capture_output=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
