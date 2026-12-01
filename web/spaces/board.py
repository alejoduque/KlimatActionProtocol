# -*- coding: utf-8 -*-
"""
The board of a session (board.js) as SVG, for the .zip and the print page.

The browser saves the board as JSON next to the notes (PadRevision.board).
The SVG is made here, from that JSON, never taken from a browser: every
number is checked and every word is escaped, so it is safe to put in a page.
It draws like board.js: cards of 220 units, Courier, black on white, and the
lines of the claim map for the arrows.
"""
import json
import math

from django.utils.encoding import force_text
from django.utils.html import escape
from django.utils.translation import ugettext as _

from premises.models import PREMISE_CLASSES, PREMISE_TYPES

CARD_WIDTH = 220
PADDING = 8
LINE_HEIGHT = 18
CHAR_WIDTH = 9
CARD_CHARS = (CARD_WIDTH - 2 * PADDING) // CHAR_WIDTH
MAX_THINGS = 2000
MAX_POINTS = 4000
LIMIT = 100000
MARGIN = 20
FONT = "'Courier New', Courier, monospace"

RELATIONS = dict((PREMISE_CLASSES[kind], label)
                 for kind, label in PREMISE_TYPES)

# the threads of the claim map (live.css), and the left line of a card
STROKES = {
    "but": {"stroke-width": "5"},
    "opposition": {"stroke-width": "5"},
    "however": {"stroke-dasharray": "7 5"},
    "continuation": {"stroke-width": "3"},
    "reformulation": {"stroke-width": "2.2", "stroke-dasharray": "0.1 5"},
    "semantic": {"stroke-width": "2.2", "stroke-dasharray": "0.1 5",
                 "stroke": "#666"},
    "speculation": {"stroke-dasharray": "7 5", "stroke": "#666"},
}
DOUBLE = ("but", "opposition")
CARD_LINES = {
    "because": 2, "but": 5, "however": 2, "continuation": 4,
    "opposition": 5, "reformulation": 2, "semantic": 2, "speculation": 2,
}


def number(value):
    """A finite number within the board, or None."""
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value) or abs(value) > LIMIT:
        return None
    return round(value, 1)


def points(values, limit=MAX_POINTS):
    if not isinstance(values, list):
        return []
    out = [number(value) for value in values[:limit * 2]]
    if any(value is None for value in out):
        return []
    return out[:len(out) - len(out) % 2]


def text_of(value, length=1000):
    return force_text(value if isinstance(value, basestring) else u"")[:length]


def wrap(text, width=CARD_CHARS):
    lines = []
    for paragraph in text.split(u"\n"):
        line = u""
        for word in paragraph.split(u" "):
            while len(word) > width:
                if line:
                    lines.append(line)
                    line = u""
                lines.append(word[:width])
                word = word[width:]
            if not line:
                line = word
            elif len(line) + 1 + len(word) <= width:
                line += u" " + word
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def fmt(value):
    return (u"%.1f" % value).rstrip(u"0").rstrip(u".")


def attributes(values):
    return u"".join(u' %s="%s"' % (key, escape(force_text(value)))
                    for key, value in sorted(values.items()))


class Card(object):
    def __init__(self, data, items):
        self.x, self.y = number(data.get("x")), number(data.get("y"))
        self.relation = None
        self.kind = None
        self.title = None
        if data.get("kind") == "doc":
            item = items.get(data.get("item")) if isinstance(
                data.get("item"), int) else None
            if item is not None:
                self.title = force_text(item.title)
                self.relation = item.relation or None
            else:
                self.title = text_of(data.get("title"), 300) or u"?"
            self.kind = RELATIONS.get(self.relation)
            self.kind = force_text(self.kind) if self.kind else _("source")
            self.lines = wrap(self.title)
        else:
            self.lines = wrap(text_of(data.get("text")))
            if data.get("from") == "notes":
                self.kind = _("from the notes")
        self.w = CARD_WIDTH
        self.h = 2 * PADDING + LINE_HEIGHT * (
            len(self.lines) + (1 if self.kind else 0))

    @property
    def valid(self):
        return self.x is not None and self.y is not None

    def centre(self):
        return self.x + self.w / 2.0, self.y + self.h / 2.0

    def clip(self, px, py):
        """Where a line from the centre towards (px, py) leaves the card."""
        cx, cy = self.centre()
        dx, dy = px - cx, py - cy
        if not dx and not dy:
            return cx, cy
        t = min((self.w / 2.0 + 4) / abs(dx) if dx else float("inf"),
                (self.h / 2.0 + 4) / abs(dy) if dy else float("inf"), 1)
        return cx + dx * t, cy + dy * t

    def svg(self):
        left = CARD_LINES.get(self.relation, 1)
        out = [u'<rect x="%s" y="%s" width="%s" height="%s" '
               u'fill="#fff" stroke="#000" stroke-width="1"/>' % (
                   fmt(self.x), fmt(self.y), self.w, self.h)]
        if self.relation or self.title is not None:
            out.append(u'<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#000" '
                       u'stroke-width="%d"%s/>' % (
                           fmt(self.x), fmt(self.y), fmt(self.x),
                           fmt(self.y + self.h), left,
                           u' stroke-dasharray="6 4"'
                           if self.relation in ("however", "speculation")
                           else u""))
        y = self.y + PADDING + 13
        if self.kind:
            out.append(u'<text x="%s" y="%s" font-size="12" fill="#666">'
                       u'%s</text>' % (fmt(self.x + PADDING), fmt(y),
                                       escape(self.kind)))
            y += LINE_HEIGHT
        for line in self.lines:
            out.append(u'<text x="%s" y="%s">%s</text>' % (
                fmt(self.x + PADDING), fmt(y), escape(line) or u" "))
            y += LINE_HEIGHT
        return u"".join(out)


class Bounds(object):
    def __init__(self):
        self.x1 = self.y1 = float("inf")
        self.x2 = self.y2 = float("-inf")

    def add(self, x, y):
        self.x1, self.y1 = min(self.x1, x), min(self.y1, y)
        self.x2, self.y2 = max(self.x2, x), max(self.y2, y)

    @property
    def empty(self):
        return self.x1 == float("inf")


def load(board):
    """The cards and shapes of a saved board, or ({}, {})."""
    try:
        data = json.loads(board) if board else {}
    except ValueError:
        return {}, {}
    if not isinstance(data, dict):
        return {}, {}
    cards = data.get("cards") if isinstance(data.get("cards"), dict) else {}
    shapes = data.get("shapes") if isinstance(data.get("shapes"), dict) \
        else {}
    return cards, shapes


def board_svg(board, items=None):
    """
    board: the JSON of PadRevision.board; items: {pk: Item} for the titles
    of the documents. Returns u"" for an empty board.
    """
    raw_cards, raw_shapes = load(board)
    items = items or {}
    cards = {}
    for key, data in sorted(raw_cards.items())[:MAX_THINGS]:
        if isinstance(data, dict):
            card = Card(data, items)
            if card.valid:
                cards[key] = card
    bounds = Bounds()
    for card in cards.values():
        bounds.add(card.x, card.y)
        bounds.add(card.x + card.w, card.y + card.h)

    drawn = []
    for key, shape in sorted(raw_shapes.items())[:MAX_THINGS]:
        if not isinstance(shape, dict):
            continue
        tool, pts = shape.get("tool"), points(shape.get("pts"))
        if tool == "arrow":
            drawn.append(arrow(shape, pts, cards, bounds))
        elif tool == "line" and len(pts) >= 4:
            path = u"M%s %s" % (fmt(pts[0]), fmt(pts[1])) + u"".join(
                u" L%s %s" % (fmt(pts[i]), fmt(pts[i + 1]))
                for i in range(2, len(pts), 2))
            for i in range(0, len(pts), 2):
                bounds.add(pts[i], pts[i + 1])
            drawn.append(u'<path d="%s" fill="none" stroke="#000" '
                         u'stroke-width="1" stroke-linecap="round" '
                         u'stroke-linejoin="round"/>' % path)
        elif tool == "box" and len(pts) == 4:
            x, y = min(pts[0], pts[2]), min(pts[1], pts[3])
            w, h = abs(pts[2] - pts[0]), abs(pts[3] - pts[1])
            bounds.add(x, y)
            bounds.add(x + w, y + h)
            drawn.append(u'<rect x="%s" y="%s" width="%s" height="%s" '
                         u'fill="none" stroke="#000" stroke-width="1"/>' % (
                             fmt(x), fmt(y), fmt(w), fmt(h)))
        elif tool == "text" and len(pts) >= 2:
            lines = text_of(shape.get("text")).split(u"\n")
            if not any(line.strip() for line in lines):
                continue
            x, y = pts[0], pts[1]
            bounds.add(x, y)
            bounds.add(x + CHAR_WIDTH * max(len(line) for line in lines),
                       y + LINE_HEIGHT * len(lines))
            drawn.append(u"".join(
                u'<text x="%s" y="%s">%s</text>' % (
                    fmt(x), fmt(y + 14 + LINE_HEIGHT * index),
                    escape(line) or u" ")
                for index, line in enumerate(lines)))

    drawn = [part for part in drawn if part]
    if bounds.empty:
        return u""
    x, y = bounds.x1 - MARGIN, bounds.y1 - MARGIN
    w, h = bounds.x2 - bounds.x1 + 2 * MARGIN, bounds.y2 - bounds.y1 + 2 * MARGIN
    return (
        u'<svg xmlns="http://www.w3.org/2000/svg" viewBox="%s %s %s %s" '
        u'width="%s" height="%s" font-family="%s" font-size="15" '
        u'fill="#000">'
        u'<defs><marker id="board-head" viewBox="0 0 10 10" refX="9" refY="5" '
        u'markerWidth="9" markerHeight="9" orient="auto-start-reverse" '
        u'markerUnits="userSpaceOnUse"><path d="M0 0 L10 5 L0 10 z" '
        u'fill="#000"/></marker></defs>'
        u'<rect x="%s" y="%s" width="%s" height="%s" fill="#fff"/>'
        u'%s%s</svg>\n' % (
            fmt(x), fmt(y), fmt(w), fmt(h), fmt(w), fmt(h), FONT,
            fmt(x), fmt(y), fmt(w), fmt(h),
            u"".join(drawn),
            u"".join(card.svg() for _, card in sorted(cards.items()))))


def arrow(shape, pts, cards, bounds):
    start = cards.get(shape.get("from")) if isinstance(
        shape.get("from"), basestring) else None
    end = cards.get(shape.get("to")) if isinstance(
        shape.get("to"), basestring) else None
    if len(pts) < 4 and not (start and end):
        return u""
    ax, ay = start.centre() if start else (pts[0], pts[1])
    bx, by = end.centre() if end else (pts[2], pts[3])
    if start:
        ax, ay = start.clip(bx, by)
    if end:
        bx, by = end.clip(ax, ay)
    bounds.add(ax, ay)
    bounds.add(bx, by)
    rel = shape.get("rel") if shape.get("rel") in RELATIONS else None
    d = u"M%s %s L%s %s" % (fmt(ax), fmt(ay), fmt(bx), fmt(by))
    style = {"stroke": "#000", "stroke-width": "1.5", "fill": "none",
             "stroke-linecap": "round"}
    style.update(STROKES.get(rel, {}))
    out = [u'<path d="%s"%s marker-end="url(#board-head)"/>' % (
        d, attributes(style))]
    if rel in DOUBLE:
        out.append(u'<path d="%s" stroke="#fff" stroke-width="2" '
                   u'fill="none"/>' % d)
    if rel:
        out.append(u'<text x="%s" y="%s" text-anchor="middle" font-size="13" '
                   u'stroke="#fff" stroke-width="4" paint-order="stroke">'
                   u'%s</text>' % (fmt((ax + bx) / 2), fmt((ay + by) / 2 - 4),
                                   escape(force_text(RELATIONS[rel]))))
    return u"".join(out)


def session_board(session, items=None):
    """The SVG of the latest saved board of a session, or u""."""
    revision = session.pad_revisions.only("board").first()
    if revision is None or not revision.board:
        return u""
    if items is None:
        ids = set()
        cards, _ = load(revision.board)
        for card in cards.values():
            if isinstance(card, dict) and isinstance(card.get("item"), int):
                ids.add(card["item"])
        items = dict((item.pk, item) for item in
                     session.space.items.filter(pk__in=ids))
    return board_svg(revision.board, items)
