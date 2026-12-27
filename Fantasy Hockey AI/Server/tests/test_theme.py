"""Light mode (app.css): every colour has a name with a value in both themes, and text can be read."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
CSS = (APP / "app.css").read_text(encoding="utf-8")
DARK, LIGHT = (dict(re.findall(r"--([\w-]+): ([^;]+);", CSS.split(start, 1)[1].split("\n}", 1)[0]))
               for start in ("\n:root {", '\n:root[data-theme="light"] {'))
# On a team's colour, the same in both; and a goal's red wash, clear in both.
FIXED = {"#FFFFFF", "rgba(255, 255, 255, .85)", "rgba(255, 255, 255, .5)", "rgba(255, 255, 255, .28)", "rgba(0, 0, 0, .45)",
         "rgba(255, 90, 95, .12)", "rgba(255, 90, 95, .35)"}
PAIRS = [(text, ground) for ground in ("ground", "ground-2", "ground-3") for text in
         ("text", "text-2", "text-3", "text-soft", "you", "you-2", "opp", "warn", "bad", "good")] + [
    ("on-you", "you"), ("ground", "live"), ("ground", "text"), ("on-text-dim", "text"), ("bad", "hurt-bad"),
    ("warn", "hurt-warn"), ("high", "high-bg"), ("low", "low-bg"), ("cold", "cold-bg"), ("hot", "hot-bg"),
    ("good", "good-bg"), ("bad", "bad-bg"), ("text-soft", "ir-bg"), ("text-soft", "chip-bg"), ("text-2", "chip-bg"),
    ("note", "note-bg"), ("bad", "err-bg"), ("sit", "sit-bg"), ("you-2", "rental-bg"), ("you-2", "ghost-bg"),
    ("open-text", "open-bg"), ("open-dim", "open-bg"), ("text", "mine-bg"), ("text-3", "mine-bg"),
    ("text", "sel-bg"), ("text-3", "banner"), ("text-2", "count-zero"), ("text", "tint-you"), ("text", "tint-opp")]


def _bright(colour):
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (p / 12.92 if p <= .03928 else ((p + .055) / 1.055) ** 2.4 for p in parts)
    return .2126 * r + .7152 * g + .0722 * b


def test_light_names_every_colour():
    assert set(LIGHT) == set(DARK) - {"sans", "mono"}


def test_no_colour_is_written_into_a_rule():
    rules = CSS.split("\n* { box-sizing", 1)[1]
    assert set(re.findall(r"#[0-9A-Fa-f]{3,8}\b|rgba?\([^)]*\)", rules)) <= FIXED
    assert not re.search(r"#[0-9A-Fa-f]{6}", (APP / "plan.js").read_text(encoding="utf-8"))


def test_light_text_can_be_read():
    poor = {}
    for text, ground in PAIRS:
        a, b = sorted((_bright(LIGHT[text]), _bright(LIGHT[ground])))
        ratio = (b + .05) / (a + .05)
        if ratio < 4.5:
            poor[f"{text} on {ground}"] = round(ratio, 2)
    assert not poor
