#!/usr/bin/env python3
"""Render presentation.pdf (submission form requires a PDF presentation)."""
import os
import textwrap

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 720
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BG, FG, ACCENT, MUTED = (13, 17, 23), (230, 237, 243), (88, 166, 255), (139, 148, 158)

PAGES = [
    ("Dark Factory", [
        "A 3-seat coding-agent factory on BAND",
        "",
        "Planner -> Builder -> Checker",
        "Plans the work, builds it, checks its own results,",
        "hands over a finished app — no human steering.",
        "",
        "Farris Blake · Guangzhou Software College (class of 2028)",
        "Dark Factory Hackathon — Starfield Labs x BAND",
    ]),
    ("The seats", [
        "Planner   brief -> ordered stages, observable done-criteria",
        "Builder   plan -> complete code + tests + Dockerfile",
        "Checker   runs tests, smoke-tests startup, PASS/FAIL verdict",
        "",
        "Every mandate is generic: no task-specific detail.",
        "Task detail lives only in the job brief pasted into the room.",
        "Mentions are the routing: a seat wakes only when @mentioned.",
    ]),
    ("Handoffs, no steering", [
        "1. Driver posts one job brief, mentioning the planner.",
        "2. Planner posts the plan, mentioning the builder.",
        "3. Builder posts finished files, mentioning the checker.",
        "4. Checker verifies with evidence, verdict to planner + driver.",
        "5. On FAIL: defect list back to builder, repair, re-verify.",
        "",
        "Nobody steers between step 1 and the verdict.",
    ]),
    ("Engineering guarantees", [
        "- Service builds/runs from a clean container, no outbound network",
        "- Standard library only; port from the PORT env var",
        "- Secrets from environment variables only; none committed",
        "- Checker PASS requires passing tests + live /health smoke test",
        "- Every handoff logged (JSON lines) and exported with the room",
        "- Open-weight models via API; no GPU, no big budget",
    ]),
    ("Rehearsal evidence (pre-kickoff)", [
        "Local pipeline ran the identical mandates end to end:",
        "plan -> build -> tests -> smoke test -> verdict.",
        "Full handoff log and produced service are in the public repo",
        "(runs/, service/).",
        "",
        "Final run: same factory, seats in BAND Desktop,",
        "on the official task after kick-off.",
    ]),
]


def page(title, lines):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((70, 60), title, font=ImageFont.truetype(FONT, 46), fill=ACCENT)
    y = 170
    for line in lines:
        for wrapped in textwrap.wrap(line, 72) or [""]:
            d.text((70, y), wrapped, font=ImageFont.truetype(FONT_R, 28), fill=FG)
            y += 42
    d.text((70, H - 56), "Dark Factory · Farris Blake",
           font=ImageFont.truetype(FONT_R, 20), fill=MUTED)
    return img


def main():
    imgs = [page(t, lines) for t, lines in PAGES]
    out = os.path.join(HERE, "presentation.pdf")
    imgs[0].save(out, save_all=True, append_images=imgs[1:])
    print("wrote", out)


if __name__ == "__main__":
    main()
