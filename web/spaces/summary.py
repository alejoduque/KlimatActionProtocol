# -*- coding: utf-8 -*-
"""
Reads a meeting summary that someone brings from a program on their own
computer, for example Muesli (https://github.com/Muesli-HQ/muesli). The
program runs on the computer of each person. KLAP only receives the result,
when the person gives it.

Two forms are read:

- Markdown: "# title", a list of metadata ("- ID: `...`", "- Date: ...",
  "- Participants: ..."), then sections ("## Notes", "## Action items"...)
  and, the last one, "## Transcript". Plain text without these marks is
  also good: then the whole text is the summary.
- JSON from "muesli-cli meetings get ID": {"ok", "command", "data", "meta"},
  with the notes in data.formattedNotes and the words in data.rawTranscript.
"""
import json
import re

DEFAULT_TITLE = u"Untitled meeting"

TITLE = re.compile(r"^#[ \t]+(.+?)[ \t]*$", re.M)
MEETING_ID = re.compile(r"^- ID:[ \t]*`([^`\n]+)`[ \t]*$", re.M)
TRANSCRIPT = re.compile(r"^##[ \t]+Transcript[ \t]*$", re.M | re.I)
METADATA_LINE = re.compile(r"^- (ID|Series|Folder):[ \t].*\n?", re.M)

# the fields of a Muesli meeting that can hold its title, date and id
TITLE_KEYS = ("title", "name")
DATE_KEYS = ("startedAt", "started_at", "startTime", "start_time", "date",
             "createdAt", "created_at")
ID_KEYS = ("id", "meetingId", "meeting_id")


def text_of(value):
    return value.strip() if isinstance(value, basestring) else u""


def first_text(data, keys):
    for key in keys:
        value = data.get(key)
        if isinstance(value, (int, long)) and not isinstance(value, bool):
            return unicode(value)
        if text_of(value):
            return text_of(value)
    return u""


def parse_export(markdown, include_transcript=False):
    """
    Returns a dict with title, body, external_id and has_transcript. The
    transcript has the exact words of everyone, so it stays out unless the
    person asks for it. It is always the last section.
    """
    text = markdown.replace("\r\n", "\n").strip()
    found = TRANSCRIPT.search(text)
    has_transcript = found is not None
    if found and not include_transcript:
        text = text[:found.start()].rstrip()

    # the metadata list is all before the first section
    head, separator, rest = text.partition("\n## ")
    title = TITLE.search(head)
    meeting_id = MEETING_ID.search(head)
    return {
        "title": title.group(1) if title else DEFAULT_TITLE,
        "body": (METADATA_LINE.sub("", head) + separator + rest).strip(),
        "external_id": meeting_id.group(1) if meeting_id else None,
        "has_transcript": has_transcript,
    }


def parse_muesli_json(text, include_transcript=False):
    """
    The same dict as parse_export, from the JSON that "muesli-cli meetings
    get ID" prints. Returns None when the text is not that JSON.
    """
    stripped = text.strip()
    if not stripped.startswith("{"):
        return None
    try:
        envelope = json.loads(stripped)
    except ValueError:
        return None
    if not isinstance(envelope, dict):
        return None
    data = envelope.get("data", envelope)
    if isinstance(data, dict) and isinstance(data.get("meeting"), dict):
        merged = dict(data["meeting"])
        merged.update(data)
        data = merged
    if not isinstance(data, dict) or not (
            "formattedNotes" in data or "rawTranscript" in data):
        return None

    notes = text_of(data.get("formattedNotes"))
    transcript = text_of(data.get("rawTranscript"))
    title = first_text(data, TITLE_KEYS)
    meeting_id = first_text(data, ID_KEYS)
    date = first_text(data, DATE_KEYS)

    # notes that are already a Markdown document keep their own title
    found = TITLE.match(notes)
    if found:
        title = title or found.group(1)
        notes = notes[found.end():].strip()

    title = title or DEFAULT_TITLE
    parts = [u"# %s" % title]
    if date:
        parts.append(u"- Date: %s" % date)
    if notes:
        parts.append(notes if notes.startswith(u"## ")
                     else u"## Notes\n\n%s" % notes)
    if transcript and include_transcript:
        parts.append(u"## Transcript\n\n%s" % transcript)
    return {
        "title": title,
        "body": u"\n\n".join(parts),
        "external_id": u"muesli:%s" % meeting_id if meeting_id else None,
        "has_transcript": bool(transcript),
    }


def parse(text, include_transcript=False):
    """Muesli's JSON when it is that, else Markdown or plain text."""
    return (parse_muesli_json(text, include_transcript) or
            parse_export(text, include_transcript))
