"""WCAG AA checks on the static UI: token contrast, literal colours, keyboard access."""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "static"
CSS = re.sub(r"/\*.*?\*/", "", (STATIC / "style.css").read_text(encoding="utf-8"), flags=re.S)
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
RULES = [(" ".join(s.split()), b) for s, b in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS)]
THEMES = ("dark", "light")


def tokens(theme):
    body = next(b for s, b in RULES if s.endswith(f':root[data-theme="{theme}"]'))
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))


def rgb(name, t):
    value = t[name].strip()
    ref = re.fullmatch(r"var\((--[\w-]+)\)", value)
    if ref:
        return rgb(ref[1], t)
    return [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def ratio(a, b):
    def lum(c):
        r, g, b_ = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# Surfaces text sits on: body (page), .card/.modal (surface), .pf-stat/.rc-card/.tag
# (raised), .input/.outcome/.strategy-card (sunken).
SURFACES = ("--page", "--surface", "--surface-raised", "--surface-sunken")
# Text colours used by rules on those surfaces: body, muted hints, .budget-amount,
# .rarity-*, .pf-message.is-error, .pf-unsupported-title, .stat-compare-table.
TEXT = ("--text", "--text-muted", "--accent-text", "--red", "--orange", "--green",
        "--rarity-normal", "--rarity-magic", "--rarity-rare", "--rarity-unique",
        "--rarity-currency")


@pytest.mark.parametrize("theme", THEMES)
def test_text_contrast(theme):
    t = tokens(theme)
    pairs = [(f, b) for f in TEXT for b in SURFACES] + [("--accent-ink", "--accent")]  # .btn--primary
    bad = [(f, b, round(ratio(rgb(f, t), rgb(b, t)), 2)) for f, b in pairs
           if ratio(rgb(f, t), rgb(b, t)) < 4.5]
    assert not bad


@pytest.mark.parametrize("theme", THEMES)
def test_focus_and_control_boundary_contrast(theme):
    # --focus: every :focus-visible outline. --border-strong: the edge of .input and .btn.
    t = tokens(theme)
    bad = [(f, b, round(ratio(rgb(f, t), rgb(b, t)), 2))
           for f in ("--focus", "--border-strong") for b in SURFACES
           if ratio(rgb(f, t), rgb(b, t)) < 3]
    assert not bad


@pytest.mark.parametrize("selector", (".input", ".btn"))
def test_controls_use_the_strong_border(selector):
    body = next(b for s, b in RULES if s == selector)
    assert re.search(r"border:\s*1px solid var\(--border-strong\)", body)


def test_no_colour_literals_outside_tokens():
    bad = []
    for selector, body in RULES:
        for prop, value in re.findall(r"([\w-]+)\s*:\s*([^;]+)", body):
            if not prop.startswith("--") and not selector.startswith(":root") \
                    and re.search(r"#[0-9a-fA-F]{3,8}\b|\b(rgba?|hsla?)\(", value):
                bad.append((selector, prop, value))
    assert not bad


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.els, self.label_for, self.depth = [], set(), 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "label":
            self.depth += 1
            self.label_for.add(a.get("for"))
        self.els.append((tag, a, self.depth > 0))

    def handle_endtag(self, tag):
        if tag == "label":
            self.depth -= 1


PAGE = Page()
PAGE.feed(HTML)


def test_no_positive_tabindex():
    assert not [a for _, a, _ in PAGE.els if int(a.get("tabindex") or 0) > 0]


def test_clickable_elements_are_keyboard_operable():
    native = {"button", "input", "select", "textarea", "a", "summary"}
    bad = [(tag, a) for tag, a, _ in PAGE.els if tag not in native and "onclick" in a
           and not ("role" in a and a.get("tabindex") == "0" and "onkeydown" in a)]
    assert not bad


def test_every_field_has_a_label():
    bad = [a.get("id") for tag, a, inside in PAGE.els
           if tag in ("input", "select", "textarea") and a.get("type") != "hidden"
           and not (inside or a.get("aria-label") or a.get("id") in PAGE.label_for)]
    assert not bad


def test_focus_style_exists():
    assert any(s == ":focus-visible" and "var(--focus)" in b for s, b in RULES)


def test_tree_viewport_is_focusable_and_labelled():
    a = next(a for _, a, _ in PAGE.els if a.get("id") == "tree-viewport")
    assert a.get("tabindex") == "0" and a.get("aria-label")
