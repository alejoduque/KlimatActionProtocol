# -*- coding: utf-8 -*-
"""
A session, or a whole space, as Markdown; and as a .zip with the Markdown,
every file, every text, and the list of all links that were shared.

The notes link to documents as "[title](#doc-ID)" (space.js writes these
lines). Here they become links that work outside KLAP:

- in a .zip: relative paths to the files and texts in the same archive, so
  the folder can be opened, moved and sent as it is;
- in a single .md: the address of a link, or only the title. A single file
  never has addresses of KLAP in it: they carry the secret token.
"""
import os
import re
import tempfile
import urllib
import zipfile

from django.db.models import Q
from django.template.defaultfilters import slugify
from django.utils.encoding import force_text
from django.utils.translation import ugettext as _
from unidecode import unidecode

from premises.models import PREMISE_CLASSES, PREMISE_TYPES
from spaces.board import session_board
from spaces.models import Item, SUMMARY, TEXT_KINDS

DOC_LINK = re.compile(r"\[([^\]\n]*)\]\(#doc-(\d+)\)")

# already compressed: stored as they are, which is faster and as small
STORED_TYPES = ("image/", "video/", "audio/", "application/pdf",
                "application/zip", "application/vnd.openxmlformats",
                "application/vnd.oasis.opendocument", "application/epub")

RELATION_LABELS = dict((PREMISE_CLASSES[kind], label)
                       for kind, label in PREMISE_TYPES)


def slug(text, fallback=u"untitled", length=60):
    return (slugify(unidecode(force_text(text or u"")))[:length].strip("-")
            or fallback)


def safe_filename(name):
    """A name that works on every system, with its extension."""
    name = unidecode(force_text(name or u"file"))
    base, ext = os.path.splitext(name)
    base = re.sub(r"[^\w.\- ]+", "_", base).strip(" ._")[:80] or "file"
    ext = re.sub(r"[^\w.]+", "", ext)[:12]
    return base + ext


def quote_path(path):
    return urllib.quote(path.encode("utf-8"), safe="/")


def session_items(session, removed=False):
    """The documents of a session: filed in it, or shared in its chat (a
    link shared again is the same document, filed where it came first)."""
    items = Item.objects.filter(
        Q(session=session) | Q(messages__session=session)).distinct()
    if not removed:
        items = items.filter(removed_at__isnull=True)
    return list(items.order_by("created_at", "id")
                .prefetch_related("categories"))


def relation_label(item):
    label = RELATION_LABELS.get(item.relation)
    return force_text(label) if label else _("source")


class Export(object):
    """
    archive: True to link to the files and texts of a .zip; prefix: where
    those are, seen from the Markdown file ("" or "../").
    """

    def __init__(self, archive=False, prefix=u""):
        self.archive = archive
        self.prefix = prefix

    def file_path(self, item):
        return u"files/%d-%s" % (item.pk, safe_filename(
            item.filename or item.title))

    def text_path(self, item):
        return u"texts/%d-%s.md" % (item.pk, slug(item.title))

    def has_file(self, item):
        return bool(item.file) and os.path.exists(item.file.path)

    def link_for(self, item):
        """Where a document is, or None."""
        if item.url:
            return item.url
        if not self.archive:
            return None
        if self.has_file(item):
            return quote_path(self.prefix + self.file_path(item))
        if item.kind in TEXT_KINDS:
            return quote_path(self.prefix + self.text_path(item))
        return None

    def linked(self, item, title=None):
        title = title or item.title
        target = self.link_for(item)
        return u"[%s](%s)" % (title, target) if target else title

    def notes(self, text, items):
        """The notes, with their "#doc-ID" lines pointing to the documents."""
        by_id = dict((item.pk, item) for item in items)

        def replace(match):
            item = by_id.get(int(match.group(2)))
            if item is None:
                try:
                    item = Item.objects.get(pk=int(match.group(2)),
                                            removed_at__isnull=True)
                except Item.DoesNotExist:
                    return match.group(1)
            return self.linked(item, match.group(1) or item.title)
        return DOC_LINK.sub(replace, text)

    def session_markdown(self, session, items=None, board=None):
        """board: the path of the board drawing in the same .zip, if any."""
        items = session_items(session) if items is None else items
        lines = [u"# %s" % session.title, u"",
                 u"- %s: %s" % (_("space"), session.space.name),
                 u"- %s: %s" % (_("started"), session.started_at.isoformat())]
        if session.ended_at:
            lines.append(u"- %s: %s" % (_("ended"),
                                        session.ended_at.isoformat()))
        meetings = getattr(session, "meetings", None)  # planned meetings
        for meeting in (meetings.all() if meetings is not None else []):
            lines.append(u"- %s: %s, %s – %s" % (
                _("planned"), meeting.title, meeting.starts_at.isoformat(),
                meeting.ends_at.isoformat()))

        for item in items:
            if item.kind == SUMMARY:
                lines += [u"", u"## %s" % item.title, u"", item.body]

        pad = session.pad_revisions.first()
        from spaces.outline import markdown_lines, rows
        claim, outline_rows = rows(session, pad)
        if claim is not None:
            # the notes are the claim: its reasons, with the notes between
            lines += [u""] + markdown_lines(
                claim, outline_rows, lambda text: self.notes(text, items))
        elif pad and pad.text.strip():
            lines += [u"", u"## %s" % _("Notes"), u"",
                      self.notes(pad.text, items)]

        if board:
            lines += [u"", u"## %s" % _("Board"), u"",
                      u"![%s](%s)" % (_("Board"), quote_path(board))]

        others = [item for item in items if item.kind != SUMMARY]
        if others:
            lines += [u"", u"## %s" % _("Documents"), u""]
            lines += [self.document_line(item) for item in others]

        messages = session.messages.order_by("id").prefetch_related("items")
        chat = [line for line in (self.message_line(m) for m in messages)
                if line]
        if chat:
            lines += [u"", u"## %s" % _("Chat"), u""] + chat
        return u"\n".join(lines) + u"\n"

    def document_line(self, item):
        where = u""
        if not self.link_for(item) and item.filename:
            where = u" (%s)" % item.filename
        tags = u", ".join(item.category_names())
        return u"- **%s** :: %s%s :: %s%s" % (
            relation_label(item), self.linked(item), where,
            item.author_name or _("someone"),
            u" [%s]" % tags if tags else u"")

    def message_line(self, message):
        attached = [self.linked(item) for item in message.items.all()
                    if item.removed_at is None and not
                    (item.url and item.url in message.text)]
        if not message.text and not attached:
            return None
        text = u" ".join([message.text] + attached).strip()
        return u"- %s %s: %s" % (message.created_at.strftime("%H:%M"),
                                 message.author_name, text)

    def links_markdown(self, title, items, messages):
        """Every address that was shared, with who shared it and where."""
        lines = [u"# %s :: %s" % (title, _("Links")), u""]
        from_chat = {}
        for message in messages:
            for item in message.items.all():
                if item.url:
                    from_chat.setdefault(item.pk, message)
        seen = set()
        for item in items:
            if not item.url or item.url in seen:
                continue
            seen.add(item.url)
            message = from_chat.get(item.pk)
            lines.append(u"- [%s](%s) :: %s :: %s :: %s" % (
                item.title, item.url,
                (message.author_name if message else item.author_name)
                or _("someone"),
                (message.created_at if message else item.created_at)
                .strftime("%Y-%m-%d %H:%M"),
                _("chat") if message else _("documents")))
        if len(lines) == 2:
            lines.append(_("No links were shared."))
        return u"\n".join(lines) + u"\n"

    def text_markdown(self, item):
        return u"# %s\n\n%s\n" % (item.title, item.body)


class Archive(object):
    """A .zip in a temporary file: written, then sent as a stream."""

    def __init__(self, root):
        self.root = root
        self.file = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)
        self.zip = zipfile.ZipFile(self.file, "w", zipfile.ZIP_DEFLATED)
        self.names = set()

    def text(self, path, text):
        name = u"%s/%s" % (self.root, path)
        if name not in self.names:
            self.names.add(name)
            self.zip.writestr(name, force_text(text).encode("utf-8"))

    def stored_file(self, path, item):
        name = u"%s/%s" % (self.root, path)
        if name in self.names:
            return
        self.names.add(name)
        stored = item.mime and item.mime.startswith(STORED_TYPES)
        self.zip.write(item.file.path, name, zipfile.ZIP_STORED if stored
                       else zipfile.ZIP_DEFLATED)

    def close(self):
        """The file, at its start, and its size."""
        self.zip.close()
        size = self.file.tell()
        self.file.seek(0)
        return self.file, size


def add_documents(archive, export, items, folder=u""):
    """The files and texts of the documents, where export links to them."""
    for item in items:
        if export.has_file(item):
            archive.stored_file(folder + export.file_path(item), item)
        elif item.kind in TEXT_KINDS:
            archive.text(folder + export.text_path(item),
                         export.text_markdown(item))


def session_archive(session):
    items = session_items(session)
    export = Export(archive=True)
    archive = Archive(u"%s-%s" % (slug(session.space.name, u"space", 40),
                                  slug(session.title, u"session", 40)))
    board = session_board(session)
    if board:
        archive.text(u"board.svg", board)
    archive.text(u"session.md", export.session_markdown(
        session, items, board=u"board.svg" if board else None))
    archive.text(u"links.md", export.links_markdown(
        session.title, items, session.messages.prefetch_related("items")))
    add_documents(archive, export, items)
    return archive


def space_archive(space, removed=False):
    """Every session of a space, its other documents, its links; with
    removed=True (for who manages it) also what was removed, apart."""
    export = Export(archive=True)
    archive = Archive(slug(space.name, u"space", 60))
    all_items = list(space.items.filter(removed_at__isnull=True)
                     .order_by("created_at", "id")
                     .prefetch_related("categories"))
    in_sessions = set()
    for session in space.sessions.order_by("started_at", "id"):
        items = session_items(session)
        in_sessions.update(item.pk for item in items)
        name = u"%s-%s" % (session.started_at.strftime("%Y-%m-%d"),
                           slug(session.title, u"session"))
        board = session_board(session)
        if board:
            archive.text(name + u".svg", board)
        archive.text(name + u".md", export.session_markdown(
            session, items, board=name + u".svg" if board else None))
    rest = [item for item in all_items if item.pk not in in_sessions]
    if rest:
        archive.text(u"documents.md", u"\n".join(
            [u"# %s :: %s" % (space.name, _("Documents")), u""] +
            [export.document_line(item) for item in rest]) + u"\n")
    archive.text(u"links.md", export.links_markdown(
        space.name, all_items, space.messages.prefetch_related("items")))
    add_documents(archive, export, all_items)

    if removed:
        gone = list(space.items.filter(removed_at__isnull=False)
                    .order_by("created_at", "id"))
        if gone:
            out = Export(archive=True, prefix=u"")
            archive.text(u"removed/removed.md", u"\n".join(
                [u"# %s :: %s" % (space.name, _("Removed")), u""] +
                [u"%s :: %s" % (out.document_line(item),
                                item.removed_at.strftime("%Y-%m-%d %H:%M"))
                 for item in gone]) + u"\n")
            add_documents(archive, out, gone, folder=u"removed/")
    return archive
