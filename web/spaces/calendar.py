# -*- coding: utf-8 -*-
"""
Planned meetings for calendars, without an account anywhere:

- an "add to Google Calendar" link with the meeting filled in;
- an .ics file of one meeting, for every other calendar;
- the .ics feed of a space, which Google Calendar and others can follow
  ("From URL"). Google reads a feed again only every few hours.

Written by hand after RFC 5545: CRLF lines, folded at 75 octets, escaped
text, times in UTC.
"""
import urllib

from django.utils.encoding import force_text
from django.utils.timezone import now, utc

PRODID = "-//KLAP//spaces//EN"


def utc_stamp(moment):
    return moment.astimezone(utc).strftime("%Y%m%dT%H%M%SZ")


def escape(text):
    text = force_text(text or u"")
    return (text.replace(u"\\", u"\\\\").replace(u";", u"\;")
            .replace(u",", u"\\,").replace(u"\r\n", u"\n")
            .replace(u"\n", u"\\n"))


def fold(line):
    """Lines of at most 75 octets; the next ones start with a space."""
    data = line.encode("utf-8")
    parts, limit = [], 75
    while len(data) > limit:
        cut = limit
        # never in the middle of a UTF-8 character
        while cut > 0 and (ord(data[cut:cut + 1]) & 0xC0) == 0x80:
            cut -= 1
        parts.append(data[:cut])
        data = data[cut:]
        limit = 74  # the space at the start counts
    parts.append(data)
    return b"\r\n ".join(parts)


def description(meeting, url):
    parts = [meeting.note.strip()] if meeting.note.strip() else []
    parts.append(u"KLAP: %s" % url)
    return u"\n\n".join(parts)


def event(meeting, url, host):
    return [
        u"BEGIN:VEVENT",
        u"UID:meeting-%d@%s" % (meeting.pk, host),
        u"DTSTAMP:%s" % utc_stamp(meeting.created_at or now()),
        u"DTSTART:%s" % utc_stamp(meeting.starts_at),
        u"DTEND:%s" % utc_stamp(meeting.ends_at),
        u"SUMMARY:%s" % escape(meeting.title),
        u"DESCRIPTION:%s" % escape(description(meeting, url)),
        u"LOCATION:%s" % escape(url),
        u"URL:%s" % url,
        u"END:VEVENT",
    ]


def ics(meetings, name, url, host):
    """url is the address of the space, or a function that gives the
    address of each meeting (a meeting can have a space of its own)."""
    lines = [u"BEGIN:VCALENDAR", u"VERSION:2.0", u"PRODID:%s" % PRODID,
             u"CALSCALE:GREGORIAN", u"METHOD:PUBLISH",
             u"X-WR-CALNAME:%s" % escape(name)]
    for meeting in meetings:
        lines += event(meeting, url(meeting) if callable(url) else url, host)
    lines.append(u"END:VCALENDAR")
    return b"\r\n".join(fold(line) for line in lines) + b"\r\n"


def google_link(meeting, url):
    query = urllib.urlencode([
        ("action", "TEMPLATE"),
        ("text", force_text(meeting.title).encode("utf-8")),
        ("dates", "%s/%s" % (utc_stamp(meeting.starts_at),
                             utc_stamp(meeting.ends_at))),
        ("details", description(meeting, url).encode("utf-8")),
        ("location", url.encode("utf-8")),
    ])
    return "https://calendar.google.com/calendar/render?" + query
