# -*- coding: utf-8 -*-
"""
A session of a space with a claim, for the exports: the claim, then its
notes and reasons in the order of the editor (outline.js), with what each
reason has (sources, signals, comments, proposals) and what this session
did to it. Written for people who were not there: names written without a
name stay "someone".
"""
from django.utils.translation import ugettext as _

from premises.outline import outline
from spaces.models import SessionReason, slots_of

MARKS = (("added", "new in this session"), ("changed", "changed in this session"))


def rows(session, revision=None):
    """(claim, rows) for the session; rows are {"kind": "note"|"reason"}."""
    contention = session.space.contention
    if contention is None:
        return None, []
    data = outline(contention)  # no viewer: anonymous names stay hidden
    slots = slots_of(revision if revision is not None
                     else session.pad_revisions.first())
    marks = {}
    for mark in SessionReason.objects.filter(session=session):
        marks.setdefault(mark.premise_id, set()).add(mark.action)
    out = [{"kind": "note", "depth": 0, "text": slots.get("notes", u"")}]
    known = set(["notes"])
    for reason in data["reasons"]:
        reason = dict(reason, kind="reason")
        done = marks.get(reason["id"], set())
        reason["mark"] = next((_(label) for action, label in MARKS
                               if action in done), None)
        out.append(reason)
        name = "notes:%d" % reason["id"]
        known.add(name)
        out.append({"kind": "note", "depth": reason["depth"] + 1,
                    "text": slots.get(name, u"")})
    for name in sorted(set(slots) - known):
        if slots[name].strip():
            out.append({"kind": "note", "depth": 0, "orphan": True,
                        "text": slots[name]})
    return data["claim"], out


def indent(text, depth):
    pad = u"  " * depth
    return u"\n".join(pad + line if line.strip() else u""
                      for line in text.rstrip().split(u"\n"))


def markdown_lines(claim, items, notes):
    """The claim and the rows as Markdown; notes(text) makes the document
    links of the notes work outside KLAP."""
    lines = [u"## %s" % claim["title"], u""]
    if claim.get("description"):
        lines += [claim["description"], u""]
    for row in items:
        depth = row["depth"]
        if row["kind"] == "note":
            if row["text"].strip():
                if row.get("orphan"):
                    lines.append(u"(%s)" % _("the reason above these notes was removed"))
                lines += [indent(notes(row["text"]), depth), u""]
            continue
        pad = u"  " * depth
        head = u"%s- **%s** (%s)" % (pad, row["label"], row["author"]["name"])
        if row.get("mark"):
            head += u" [%s]" % row["mark"]
        lines.append(u"%s: %s" % (head, row["text"]))
        inner = pad + u"  "
        if row["anchor"]:
            lines.append(u"%s- %s: \"%s\"" % (inner, _("about the words"),
                                              row["anchor"]["text"]))
        if row["sources"]:
            lines.append(u"%s- %s: %s" % (inner, _("sources"),
                                          row["sources"].replace(u"\n", u" ")))
        signals = row["signals"]
        if signals["agree"] or signals["unsure"] or signals["object"]:
            lines.append(u"%s- %s %d · %s %d · %s %d" % (
                inner, _("agree"), signals["agree"], _("unsure"),
                signals["unsure"], _("object"), signals["object"]))
        for comment in row["comments"]:
            lines.append(u"%s- > %s — %s" % (inner, comment["text"].replace(
                u"\n", u" "), comment["author"]["name"]))
        for proposal in row["proposals"]:
            what = (_("remove this reason") if proposal["kind"] == "remove"
                    else u"«%s»" % (proposal["text"] or proposal["label"] or u""))
            lines.append(u"%s- %s (%s): %s — %s" % (
                inner, _("proposed by"), proposal["author"]["name"], what,
                _("waiting")))
        lines.append(u"")
    return lines
