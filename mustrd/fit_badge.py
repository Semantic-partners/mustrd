"""The ontology fit badge: one SVG, in the flat shields.io style, for a README.

The figures are `mustrd.cq.ontology_fit` of the run's coverage — the same ones the
coverage graph stores as cov:ontologyFit (see ADR 0008). This module only draws
them, from `templates/badge.svg.jinja`.

Text widths are estimated per character rather than measured: that needs no font,
and a badge a pixel or two too wide is fine.
"""
import math
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from mustrd.cq import ontology_fit

LABEL = "ontology fit"
LABEL_COLOUR = "#555"               # grey, as shields.io
OVERALL_LABEL_COLOUR = "#1e3a8a"    # dark blue: the pooled badge of a `{config}` run
TEMPLATE_FOLDER = Path(__file__).parent / "templates"

# Rough advance widths (px) in Verdana 11px; any other character counts as 7.
_WIDTHS = {**dict.fromkeys(" ,.:;!|ijlft", 4), **dict.fromkeys("()r", 5),
           **dict.fromkeys("mwMW", 10), "%": 12}
_PADDING = 10   # 5px either side of the text


def _text_width(text):
    return sum(_WIDTHS.get(c, 7) for c in text) + _PADDING


def _pct(ratio):
    # Half up, like the viewer's Math.round (Python's round() rounds half to even).
    return math.floor(ratio * 100 + 0.5)


def colour(fit_pct):
    """Red below 50, orange below 80, green from 80 (shields.io's shades)."""
    return "#e05d44" if fit_pct < 50 else "#fe7d37" if fit_pct < 80 else "#4c1"


def badge_text(scores):
    """The badge's value, e.g. '87% (terms 88%, CQs 86%)'."""
    return (f"{_pct(scores['fit'])}% (terms {_pct(scores['terms'])}%, "
            f"CQs {_pct(scores['cqs'])}%)")


def render_badge(scores, overall=False):
    """The SVG for `scores` ({fit, terms, cqs} ratios, from ontology_fit). The
    `overall` badge has a dark-blue label, to tell it from the per-config ones."""
    value = badge_text(scores)
    label_width, value_width = _text_width(LABEL), _text_width(value)
    # autoescape: the SVG is XML, so escape whatever ends up in the text.
    env = Environment(loader=FileSystemLoader(TEMPLATE_FOLDER), autoescape=True)
    return env.get_template("badge.svg.jinja").render(
        label=LABEL, value=value, colour=colour(_pct(scores["fit"])),
        label_colour=OVERALL_LABEL_COLOUR if overall else LABEL_COLOUR,
        label_width=label_width, value_width=value_width,
        width=label_width + value_width)


def write_badge(path, coverage, overall=False):
    """Write the badge for a run's `coverage` dict to `path`; returns the one-line
    summary for the terminal, e.g. 'ontology fit: 87% (terms 88%, CQs 86%)'."""
    scores = ontology_fit(coverage)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_badge(scores, overall), encoding="utf-8")
    return f"{LABEL}: {badge_text(scores)}"
