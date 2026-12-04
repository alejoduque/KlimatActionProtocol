# -*- coding: utf-8 -*-
import base64
import binascii
import hashlib
import json
import re
import urllib
from datetime import timedelta
from urlparse import urlparse
from wsgiref.util import FileWrapper

from django.conf import settings
from django.core.cache import cache
from django.core.urlresolvers import reverse
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse, StreamingHttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_datetime
from django.utils.timezone import localtime, now
from django.utils.translation import get_language, ugettext as _
from django.views.generic import View

from markdown2 import markdown

from main.ice import ice_servers
from premises.constants import MAX_PREMISE_CONTENT_LENGTH
from premises.models import (Contention, PREMISE_CLASSES, PREMISE_HELP,
                             PREMISE_TYPES)
from spaces import calendar, categorize, export, filetypes, summary
from spaces.board import session_board
from spaces.export import Export
from spaces.models import (Category, ChatMessage, GroupDoor, Item, LogEntry,
                           Meeting,
                           PadRevision, RELATIONS, Session, Space, TEXT_KINDS,
                           ITEM_KINDS, MAX_NAME_LENGTH, SOURCE_IMPORT,
                           SOURCE_CHAT, SOURCE_UPLOAD, SUMMARY, TEXT, URL,
                           SessionReason, slots_of, groups_of, in_group, name_of,
                           render_markdown)

MAX_SPACE_NAME = 120
MAX_TITLE = 200
MAX_CHAT_TEXT = 4000
MAX_CATEGORIES = 10
MAX_CATEGORY_NAME = 40
MAX_PAD_STATE = 4 * 1024 * 1024
MAX_BOARD = 1024 * 1024  # characters of JSON
MAX_MEETINGS = 200
MAX_MEETING = timedelta(hours=24)
MEETING_AHEAD = timedelta(days=2 * 366)
# "start" a session with a planned meeting from this long before it
MEETING_EARLY = timedelta(hours=1)
MIN_PAD_SAVE_SECONDS = 5
# wrong passwords at a door, per address, before it waits
DOOR_TRIES = 10
DOOR_WAIT = 600  # seconds
PAGE_SIZE = 100

LINK = re.compile(r"https?://[^\s<>\"']+", re.I)


def json_response(data, status=200):
    return HttpResponse(json.dumps(data), status=status,
                        content_type="application/json")


def error(message, status=400):
    return json_response({"error": unicode(message)}, status=status)


def client_ip(request):
    # nginx sets X-Real-IP; gunicorn only sees nginx in REMOTE_ADDR
    return (request.META.get("HTTP_X_REAL_IP") or
            request.META.get("REMOTE_ADDR") or "unknown")


def over_limit(request, name, limit, seconds=3600):
    """True when this address has used up its turns for this action."""
    key = "spaces:limit:%s:%s" % (name, client_ip(request))
    cache.add(key, 0, seconds)
    try:
        return cache.incr(key) > limit
    except ValueError:
        return False


def clean_filename(name):
    name = (name or u"").replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = u"".join(c for c in name if c >= u" " and c != u"\x7f")
    return name[-255:] or u"file"


def valid_link(url):
    parts = urlparse(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def script_json(data):
    # escaped so the JSON can't close the <script> it is printed in
    return json.dumps(data).replace("<", "\\u003c")


class SpaceView(View):
    """Every view of a space: the token of the address is the only key."""

    def dispatch(self, request, *args, **kwargs):
        self.space = get_object_or_404(Space, token=kwargs.pop("token"))
        self.slug = kwargs.pop("slug", None)
        response = super(SpaceView, self).dispatch(request, *args, **kwargs)
        # the address is the key: it must not go to the sites people click.
        # KLAP itself gets it: over https Django refuses a POST without it.
        response["Referrer-Policy"] = "same-origin"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response

    def body(self):
        """The JSON body of the request, or {} when it is not a JSON object."""
        try:
            data = json.loads(self.request.body)
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def visitor_name(self, supplied):
        """The name a person gave in the room; kept on the guest profile."""
        user = self.request.user
        if isinstance(supplied, basestring) and supplied.strip():
            name = supplied.strip()[:MAX_NAME_LENGTH]
            if user.first_name != name:
                user.first_name = name
                user.save(update_fields=["first_name"])
        return name_of(user)

    def log(self, action, detail=u"", session=None, item=None, name=None):
        LogEntry.objects.create(
            space=self.space, session=session, item=item,
            actor=self.request.user,
            actor_name=name if name is not None else name_of(self.request.user),
            action=action, detail=detail[:500])

    def get_session(self, pk):
        return get_object_or_404(Session, space=self.space, pk=pk)

    def get_item(self, pk, removed=False):
        """An item of this space. Removed ones only with removed=True, for
        who manages the space (the creator, staff, its group)."""
        if removed and self.space.can_manage(self.request.user):
            return get_object_or_404(Item, space=self.space, pk=pk)
        return get_object_or_404(Item, space=self.space, pk=pk,
                                 removed_at__isnull=True)

    def session_of(self, value):
        """A session of this space from an id in a request, or None."""
        try:
            return self.space.sessions.get(pk=int(value))
        except (Session.DoesNotExist, TypeError, ValueError):
            return None

    def space_url(self):
        return self.request.build_absolute_uri(self.space.get_absolute_url())

    def meeting_url(self, meeting):
        """Where the calendars send people: the space of the meeting."""
        return self.request.build_absolute_uri(
            meeting.url_space().get_absolute_url())

    def meeting_data(self, meeting):
        branch = meeting.branch
        return {
            "branch": {"name": branch.name,
                       "url": branch.get_absolute_url()} if branch else None,
            "id": meeting.pk,
            "title": meeting.title,
            "starts_at": meeting.starts_at.isoformat(),
            "ends_at": meeting.ends_at.isoformat(),
            "note": meeting.note,
            "session": meeting.session_id,
            "author": meeting.created_by_name,
            "google": calendar.google_link(meeting, self.meeting_url(meeting)),
            "ics": reverse("space_meeting_ics",
                           args=[self.space.token, meeting.pk]),
        }

    def category_names(self):
        return list(self.space.categories.values_list("name", flat=True))

    def suggestions(self, title=u"", body=u"", url=u""):
        return json.dumps(categorize.suggest(
            self.category_names(), get_language(),
            title=title, body=body, url=url))

    def set_categories(self, item, names):
        """Returns False when the list is not valid."""
        if not isinstance(names, list) or len(names) > MAX_CATEGORIES:
            return False
        categories = []
        for name in names:
            if not isinstance(name, basestring):
                return False
            name = name.strip()[:MAX_CATEGORY_NAME]
            if not name:
                continue
            existing = self.space.categories.filter(name__iexact=name).first()
            categories.append(existing or Category.objects.get_or_create(
                space=self.space, name=name)[0])
        item.categories = categories
        return True


class SpaceCreateView(View):
    def get(self, request):
        return render(request, "spaces/create.html", {
            "claim": Contention.objects.filter(
                slug=request.GET.get("claim", "")).first(),
            "groups": groups_of(request.user),
        })

    def post(self, request):
        name = request.POST.get("name", "").strip()[:MAX_SPACE_NAME]
        claim = Contention.objects.filter(
            slug=request.POST.get("claim", "")).first()
        groups = groups_of(request.user)
        group_id = request.POST.get("group", "")
        group = groups.filter(pk=group_id).first() \
            if group_id.isdigit() else None
        if not name:
            return render(request, "spaces/create.html", {
                "claim": claim, "groups": groups,
                "error": _("The space needs a name.")
            }, status=400)
        if over_limit(request, "create", settings.SPACE_CREATE_PER_HOUR):
            return render(request, "spaces/create.html", {
                "claim": claim, "groups": groups,
                "error": _("Too many new spaces from this address. "
                           "Try again later.")
            }, status=429)
        space = Space.objects.create(name=name, creator=request.user,
                                     contention=claim, group=group)
        LogEntry.objects.create(space=space, actor=request.user,
                                actor_name=name_of(request.user),
                                action="space_created", detail=name)
        return redirect(space)


class SpaceDetailView(SpaceView):
    def config(self):
        request, space = self.request, self.space
        token = space.token

        def url(name, *args):
            return reverse(name, args=(token,) + args)

        def per_id(name):
            # the id is the last "/0": a token can also start with "0"
            head, tail = url(name, 0).rsplit("/0", 1)
            return head + "/{id}" + tail

        per_session = per_item = per_id

        return {
            "room": space.room,
            "wsUrl": settings.REALTIME_WS_URL,
            "iceServers": ice_servers(request.user),
            "csrfToken": get_token(request),
            "name": name_of(request.user),
            # the account of this browser: the same colour in every tab
            "userId": request.user.pk,
            # a guest without a name is asked for one before the chat
            "named": bool(request.user.first_name),
            "maxFileBytes": settings.SPACE_MAX_FILE_BYTES,
            "kinds": [{"kind": kind, "label": unicode(label)}
                      for kind, label in ITEM_KINDS],
            # the reason types of the claim map, for documents and notes
            "relations": [{"class": PREMISE_CLASSES[kind], "type": kind,
                           "label": unicode(label),
                           "help": unicode(PREMISE_HELP[kind])}
                          for kind, label in PREMISE_TYPES],
            "maxLength": MAX_PREMISE_CONTENT_LENGTH,
            "spaceName": space.name,
            "canManage": space.can_manage(request.user),
            "group": space.group.name if space.group else None,
            "groups": [{"id": group.pk, "name": group.name}
                       for group in groups_of(request.user)],
            "urls": {
                "state": url("space_state"),
                "name": url("space_name"),
                "rename": url("space_rename"),
                "rotate": url("space_rotate"),
                "items": url("space_items"),
                "upload": url("space_item_upload"),
                "itemNew": url("space_item_new"),
                "item": per_item("space_item"),
                "itemRemove": per_item("space_item_remove"),
                "itemRestore": per_item("space_item_restore"),
                "group": url("space_group"),
                "groupSpaces": reverse("space_group_list", args=[0])
                .replace("/0/", "/{id}/"),
                "itemSession": per_item("space_item_session"),
                "chat": url("space_chat"),
                "chatPost": url("space_chat_post"),
                "sessionNew": url("space_session_new"),
                "sessionEnd": per_session("space_session_end"),
                "sessionExport": per_session("space_session_export"),
                "sessionZip": per_session("space_session_zip"),
                "sessionPrint": per_session("space_session_print"),
                "meetingNew": url("space_meeting_new"),
                "meetingRemove": per_id("space_meeting_remove"),
                "calendar": request.build_absolute_uri(
                    url("space_calendar")),
                "pad": per_session("space_pad"),
                "padRevisions": per_session("space_pad_revisions"),
                "takingNotes": per_session("space_taking_notes"),
                "summaryImport": per_session("space_summary_import"),
                "log": url("space_log"),
                "claim": url("space_claim"),
                "claimEdit": url("space_claim_edit"),
                "reason": url("space_reason_on", "act", 0).replace(
                    "/act/0", "/{action}/{id}"),
                "reasonNew": url("space_reason", "create"),
            },
            "claim": {"slug": space.contention.slug,
                      "url": space.contention.get_absolute_url(),
                      "room": "klap:%s" % space.contention.slug}
            if space.contention else None,
        }

    def get(self, request):
        # the address shows the name of the space as it is now
        if (self.slug or u"") != self.space.slug:
            return redirect(self.space.get_absolute_url())
        parent = self.space.parent
        return render(request, "spaces/space.html", {
            "space": self.space,
            # the way back to the main space, for those who keep it
            "parent": parent if parent and parent.can_manage(request.user)
            else None,
            "space_config": script_json(self.config()),
        })


class SpaceRotateView(SpaceView):
    """A new secret link. The old one stops working at once."""

    def post(self, request):
        if not self.space.can_manage(request.user):
            return error(_("Only who made the space can change its link."), 403)
        self.space.rotate_token()
        self.log("link_rotated")
        return json_response({"url": self.space.get_absolute_url()})


class SpaceNameView(SpaceView):
    """The name a person gives when they enter. It stays for the next visit."""

    def post(self, request):
        name = self.body().get("name")
        if not isinstance(name, basestring) or not name.strip():
            return error(_("Write your name."))
        return json_response({"name": self.visitor_name(name)})


class SpaceRenameView(SpaceView):
    """The name of the space, and so its address. Everyone in it can change
    it, like everything else here; the history keeps the old name."""

    def post(self, request):
        name = self.body().get("name")
        if not isinstance(name, basestring) or not name.strip():
            return error(_("The space needs a name."))
        name = name.strip()[:MAX_SPACE_NAME]
        old = self.space.name
        if name != old:
            self.space.name = name
            self.space.save(update_fields=["name"])
            self.log("space_renamed", u"%s -> %s" % (old, name))
        return json_response({"name": name,
                              "url": self.space.get_absolute_url()})


class SpaceStateView(SpaceView):
    def get(self, request):
        space = self.space
        current = space.open_session()
        return json_response({
            "name": space.name,
            "url": space.get_absolute_url(),
            "sessions": [session.serialize()
                         for session in space.sessions.all()[:PAGE_SIZE]],
            "current": current and current.pk,
            "categories": self.category_names(),
            "usedBytes": space.used_bytes(),
            "maxBytes": settings.SPACE_MAX_BYTES,
            # what is still to come, and what started in the last hours
            "meetings": [self.meeting_data(meeting) for meeting in
                         space.meetings.filter(
                             ends_at__gte=now() - timedelta(hours=12))[:50]],
        })


class SpaceLogView(SpaceView):
    def get(self, request):
        entries = self.space.log.select_related("session", "item")
        session = self.session_of(request.GET.get("session"))
        if session:
            entries = entries.filter(session=session)
        return render(request, "spaces/log.html", {
            "space": self.space,
            "session": session,
            "entries": entries[:500],
        })


class SessionCreateView(SpaceView):
    def post(self, request):
        data = self.body()
        current = self.space.open_session()
        if current:
            # one meeting at a time: someone else has just started it
            return json_response({"session": current.serialize()})
        title = data.get("title")
        # a planned meeting becomes this session
        meeting = None
        if str(data.get("meeting", "")).isdigit():
            meeting = self.space.meetings.filter(
                pk=int(data["meeting"]), session__isnull=True,
                branch__isnull=True,
                starts_at__lte=now() + MEETING_EARLY).first()
        if not isinstance(title, basestring) or not title.strip():
            title = meeting.title if meeting else \
                now().strftime("%Y-%m-%d %H:%M")
        name = self.visitor_name(data.get("name"))
        session = Session.objects.create(space=self.space,
                                         title=title.strip()[:MAX_TITLE],
                                         started_by=request.user)
        if meeting:
            meeting.session = session
            meeting.save(update_fields=["session"])
        self.log("session_started", session.title, session=session, name=name)
        return json_response({"session": session.serialize()})


class SessionEndView(SpaceView):
    def post(self, request, pk):
        session = self.get_session(pk)
        if session.ended_at is None:
            session.ended_at = now()
            session.save(update_fields=["ended_at"])
            self.log("session_ended", session.title, session=session)
        return json_response({"session": session.serialize()})


class SessionExportView(SpaceView):
    """A session as one Markdown file, to keep it outside KLAP too."""

    def get(self, request, pk):
        session = self.get_session(pk)
        response = HttpResponse(Export().session_markdown(session),
                                content_type="text/markdown; charset=utf-8")
        response["Content-Disposition"] = (
            'attachment; filename="session-%d.md"' % session.pk)
        return response


def zip_response(archive, filename):
    stream, size = archive.close()
    response = StreamingHttpResponse(FileWrapper(stream, 64 * 1024),
                                     content_type="application/zip")
    response["Content-Length"] = str(size)
    response["Content-Disposition"] = 'attachment; filename="%s"' % filename
    return response


class SessionArchiveView(SpaceView):
    """A session as a .zip: its Markdown, with links that open the files,
    the texts and the list of all links, in the same folder."""

    def get(self, request, pk):
        session = self.get_session(pk)
        archive = export.session_archive(session)
        self.log("session_downloaded", session.title, session=session)
        return zip_response(archive, "%s.zip" % archive.root)


class SessionPrintView(SpaceView):
    """A session as a page to print, or to save as PDF with the browser:
    the Markdown of the session, and the board as a drawing."""

    def get(self, request, pk):
        session = self.get_session(pk)
        text = Export().session_markdown(session)
        response = render(request, "spaces/print.html", {
            "space": self.space,
            "session": session,
            "html": markdown(text, safe_mode="escape",
                             extras=["break-on-newline"]),
            "board": session_board(session),
        })
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response


class SpaceArchiveView(SpaceView):
    """Everything of a space as a .zip. Who manages the space also gets
    what was removed, in a folder of its own."""

    def get(self, request):
        archive = export.space_archive(
            self.space, removed=self.space.can_manage(request.user))
        self.log("space_downloaded")
        return zip_response(archive, "%s.zip" % archive.root)


class MeetingCreateView(SpaceView):
    """A meeting planned for later, for the calendars of everyone."""

    def post(self, request):
        data = self.body()
        title = data.get("title")
        if not isinstance(title, basestring) or not title.strip():
            return error(_("The meeting needs a title."))
        starts = parse_datetime(str(data.get("starts_at") or ""))
        ends = parse_datetime(str(data.get("ends_at") or ""))
        if starts is None or ends is None or starts.tzinfo is None or \
                ends.tzinfo is None:
            return error(_("The date or the time is not valid."))
        if not starts < ends <= starts + MAX_MEETING:
            return error(_("A meeting ends after it starts, and on the "
                           "same day or the next."))
        if starts > now() + MEETING_AHEAD or ends < now():
            return error(_("The meeting is in the past or too far ahead."))
        if self.space.meetings.count() >= MAX_MEETINGS:
            return error(_("This space has too many meetings."), 429)
        note = data.get("note") if isinstance(data.get("note"),
                                              basestring) else u""
        name = self.visitor_name(data.get("name"))
        fields = dict(title=title.strip()[:MAX_TITLE], starts_at=starts,
                      ends_at=ends, note=note.strip()[:2000],
                      created_by=request.user, created_by_name=name)
        branch = None
        if self.space.branches_on:
            branch = self.make_branch(fields)
        meeting = Meeting.objects.create(space=self.space, branch=branch,
                                         **fields)
        self.log("meeting_planned", u"%s :: %s" % (
            meeting.title, meeting.starts_at.isoformat()), name=name)
        return json_response({"meeting": self.meeting_data(meeting)})


    def make_branch(self, fields):
        """
        The space of a meeting planned in a main space: same group and
        claim, a link back, and the meeting itself, so that it starts there
        and is in the calendar of the branch too.
        """
        space = self.space
        when = localtime(fields["starts_at"]).strftime("%Y-%m-%d")
        branch = Space.objects.create(
            name=(u"%s :: %s" % (fields["title"], when))[:MAX_SPACE_NAME],
            creator=self.request.user, contention=space.contention,
            group=space.group, parent=space)
        Meeting.objects.create(space=branch, **fields)
        LogEntry.objects.create(space=branch, actor=self.request.user,
                                actor_name=fields["created_by_name"],
                                action="space_created", detail=branch.name)
        self.log("branch_created", branch.name,
                 name=fields["created_by_name"])
        return branch


class MeetingRemoveView(SpaceView):
    def post(self, request, pk):
        meeting = get_object_or_404(Meeting, space=self.space, pk=pk)
        self.log("meeting_removed", u"%s :: %s" % (
            meeting.title, meeting.starts_at.isoformat()))
        meeting.delete()
        return json_response({"ok": True})


def calendar_response(content, filename=None):
    response = HttpResponse(content, content_type="text/calendar; "
                                                 "charset=utf-8")
    if filename:
        response["Content-Disposition"] = \
            'attachment; filename="%s"' % filename
    return response


class MeetingIcsView(SpaceView):
    """One meeting, for any calendar."""

    def get(self, request, pk):
        meeting = get_object_or_404(Meeting, space=self.space, pk=pk)
        return calendar_response(
            calendar.ics([meeting], self.space.name, self.meeting_url,
                         request.get_host()),
            "%s.ics" % export.slug(meeting.title, u"meeting"))


class SpaceCalendarView(SpaceView):
    """All meetings of the space as a feed that calendars follow. Its
    address has the secret token, like the space."""

    def get(self, request):
        meetings = self.space.meetings.filter(
            ends_at__gte=now() - timedelta(days=90))
        return calendar_response(calendar.ics(
            meetings.select_related("branch"), self.space.name,
            self.meeting_url, request.get_host()))


class TakingNotesView(SpaceView):
    """Someone says that they record the meeting with a note taker."""

    def post(self, request, pk):
        session = self.get_session(pk)
        data = self.body()
        name = self.visitor_name(data.get("name"))
        self.log("notes_on" if data.get("on") else "notes_off",
                 session=session, name=name)
        return json_response({"ok": True})


class ItemListView(SpaceView):
    def get(self, request):
        removed = (request.GET.get("removed") == "1" and
                   self.space.can_manage(request.user))
        items = (self.space.items.filter(removed_at__isnull=not removed)
                 .select_related("space").prefetch_related("categories"))
        if request.GET.get("kind"):
            items = items.filter(kind=request.GET["kind"])
        if request.GET.get("category"):
            items = items.filter(categories__name=request.GET["category"])
        session = self.session_of(request.GET.get("session"))
        if session:
            items = items.filter(session=session)
        query = request.GET.get("q", "").strip()
        if query:
            items = items.filter(Q(title__icontains=query) |
                                 Q(body__icontains=query) |
                                 Q(filename__icontains=query) |
                                 Q(url__icontains=query))
        return json_response({
            "items": [item.serialize() for item in items[:PAGE_SIZE * 2]]
        })


class ItemUploadView(SpaceView):
    """
    One file, from the library or from the chat. Multipart fields: file, and
    optional name, title, session, caption, pasted, chat ("1" also posts it
    in the chat).
    """

    def post(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            return error(_("There is no file."))
        if upload.size > settings.SPACE_MAX_FILE_BYTES:
            return error(_("The file is too big."), 413)
        if over_limit(request, "upload", settings.SPACE_UPLOADS_PER_HOUR):
            return error(_("Too many files from this address. "
                           "Try again later."), 429)
        if self.space.used_bytes() + upload.size > settings.SPACE_MAX_BYTES:
            return error(_("This space is full. Removed files count until "
                           "an administrator deletes them."), 413)

        filename = clean_filename(upload.name)
        found = filetypes.sniff(upload, filename)
        if found is None:
            return error(_("KLAP does not accept this type of file."), 415)
        mime, extension = found

        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        upload.seek(0)

        post = request.POST
        name = self.visitor_name(post.get("name"))
        from_chat = post.get("chat") == "1"
        session = self.session_of(post.get("session"))
        title = post.get("title", "").strip()[:255] or filename

        item = Item(space=self.space, session=session, author=request.user,
                    author_name=name, title=title, filename=filename,
                    kind=filetypes.kind_of(mime, filename,
                                           post.get("pasted") == "1"),
                    source=SOURCE_CHAT if from_chat else SOURCE_UPLOAD,
                    size=upload.size, sha256=digest.hexdigest(), mime=mime,
                    suggested=self.suggestions(title=title))
        item.file.save(filename, upload, save=False)
        item.save()
        item.snapshot(request.user, name)
        self.log("item_added", item.title, session=session, item=item,
                 name=name)

        data = {"item": item.serialize()}
        if from_chat:
            message = ChatMessage.objects.create(
                space=self.space, session=session, author=request.user,
                author_name=name,
                text=post.get("caption", "").strip()[:MAX_CHAT_TEXT])
            message.items.add(item)
            data["message"] = message.serialize()
        return json_response(data)


class ItemCreateView(SpaceView):
    """A link or a text, from a JSON body."""

    def post(self, request):
        data = self.body()
        name = self.visitor_name(data.get("name"))
        session = self.session_of(data.get("session"))
        title = data.get("title")
        title = title.strip()[:255] if isinstance(title, basestring) else u""
        url = data.get("url")

        if url:
            if not isinstance(url, basestring) or len(url) > 2000 or \
                    not valid_link(url.strip()):
                return error(_("This is not a link that starts with http."))
            url = url.strip()
            item = Item(space=self.space, kind=URL, url=url,
                        title=title or categorize.host_of(url),
                        suggested=self.suggestions(title=title, url=url))
        else:
            body = data.get("body")
            if not isinstance(body, basestring) or not body.strip():
                return error(_("The text is empty."))
            if len(body) > settings.SPACE_MAX_TEXT:
                return error(_("The text is too long."), 413)
            if not title:
                return error(_("The text needs a title."))
            item = Item(space=self.space, kind=TEXT, title=title, body=body,
                        suggested=self.suggestions(title=title, body=body))

        item.session = session
        item.author = request.user
        item.author_name = name
        item.save()
        item.snapshot(request.user, name)
        self.log("item_added", item.title, session=session, item=item,
                 name=name)
        return json_response({"item": item.serialize()})


class ItemDetailView(SpaceView):
    def get(self, request, pk):
        item = self.get_item(pk, removed=True)
        return json_response({
            "item": item.serialize(full=True),
            "canRemove": item.can_remove(request.user),
            "history": [revision.serialize()
                        for revision in item.revisions.all()[:PAGE_SIZE]],
        })

    def post(self, request, pk):
        item = self.get_item(pk)
        data = self.body()
        name = self.visitor_name(data.get("name"))
        before = (item.title, item.body, sorted(item.category_names()))

        if isinstance(data.get("title"), basestring) and data["title"].strip():
            item.title = data["title"].strip()[:255]
        if item.kind in TEXT_KINDS and isinstance(data.get("body"), basestring):
            if len(data["body"]) > settings.SPACE_MAX_TEXT:
                return error(_("The text is too long."), 413)
            item.body = data["body"]
        if "categories" in data and \
                not self.set_categories(item, data["categories"]):
            return error(_("The categories are not valid."))
        relation = data.get("relation")
        if relation is not None:
            if relation not in RELATIONS and relation != "":
                return error(_("This is not a reason type."))
            if relation != item.relation:
                item.relation = relation
                item.save(update_fields=["relation"])
                self.log("item_related", u"%s :: %s" % (
                    item.title, relation or u"-"), session=item.session,
                    item=item, name=name)

        if before != (item.title, item.body, sorted(item.category_names())):
            item.save(update_fields=["title", "body"])
            item.snapshot(request.user, name)
            self.log("item_edited", item.title, session=item.session,
                     item=item, name=name)
        return json_response({"item": item.serialize(full=True)})


class ItemRemoveView(SpaceView):
    def post(self, request, pk):
        item = self.get_item(pk)
        if not item.can_remove(request.user):
            return error(_("Only who added it or made the space can remove "
                           "it."), 403)
        item.removed_at = now()
        item.save(update_fields=["removed_at"])
        self.log("item_removed", item.title, session=item.session, item=item)
        return json_response({"ok": True})


class ItemRestoreView(SpaceView):
    """Brings back a removed document, with its file (until staff delete
    the stored files for good)."""

    def post(self, request, pk):
        if not self.space.can_manage(request.user):
            return error(_("Only who keeps the space can bring documents "
                           "back."), 403)
        item = get_object_or_404(Item, space=self.space, pk=pk)
        if item.removed_at is not None:
            item.removed_at = None
            item.save(update_fields=["removed_at"])
            self.log("item_restored", item.title, session=item.session,
                     item=item)
        return json_response({"item": item.serialize(full=True)})


class SpaceGroupView(SpaceView):
    """A member of a group keeps the space under that group, or lets go."""

    def post(self, request):
        user, space = request.user, self.space
        value = self.body().get("group")
        groups = groups_of(user)
        if value in (None, ""):
            if not (space.group_id and (user.is_staff or
                                        in_group(user, space.group_id))):
                return error(_("Only a member of the group can do this."),
                             403)
            group = None
        else:
            group = groups.filter(pk=value).first() \
                if str(value).isdigit() else None
            if group is None:
                return error(_("Only a member of the group can do this."),
                             403)
        old = space.group.name if space.group else u""
        space.group = group
        space.save(update_fields=["group"])
        self.log("space_group", u"%s -> %s" % (old or u"-",
                                                group.name if group else u"-"))
        return json_response({"group": group.name if group else None})


class DoorView(View):
    """
    The way into a group with its shared password (for example
    /paranarra). The account of this browser joins the group, with the name
    the person gives, and goes to the main space of the group.
    """
    template = "spaces/door.html"

    def page(self, door, status=200, error=None):
        response = render(self.request, self.template, {
            "door": door, "error": error,
            "member": in_group(self.request.user, door.group_id),
        }, status=status)
        response["Referrer-Policy"] = "same-origin"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response

    def get(self, request, slug):
        door = get_object_or_404(GroupDoor, slug=slug)
        if in_group(request.user, door.group_id) and door.main_space:
            return redirect(door.main_space)
        return self.page(door)

    def post(self, request, slug):
        door = get_object_or_404(GroupDoor, slug=slug)
        key = "spaces:door:%s:%s" % (door.pk, client_ip(request))
        if (cache.get(key) or 0) >= DOOR_TRIES:
            return self.page(door, 429, _(
                "Too many wrong passwords from this address. Wait ten "
                "minutes, then try again."))
        if not door.check_password(request.POST.get("password", "")):
            cache.add(key, 0, DOOR_WAIT)
            try:
                cache.incr(key)
            except ValueError:
                pass
            return self.page(door, 403, _("This is not the password."))
        cache.delete(key)
        request.user.groups.add(door.group)
        name = request.POST.get("name", "").strip()[:MAX_NAME_LENGTH]
        if name and request.user.first_name != name:
            request.user.first_name = name
            request.user.save(update_fields=["first_name"])
        if door.main_space:
            LogEntry.objects.create(space=door.main_space, actor=request.user,
                                    actor_name=name_of(request.user),
                                    action="door_opened",
                                    detail=door.group.name)
            return redirect(door.main_space)
        return redirect("space_group_list", door.group_id)


class GroupSpacesView(View):
    """The spaces a group keeps, for its members: their links, what is in
    them, and what was removed. The place to find a lost link."""

    def get(self, request, group_id):
        group = get_object_or_404(groups_of(request.user), pk=group_id)
        rows = {}
        for space in group.spaces.order_by("-created_at"):
            last = space.log.order_by("-created_at").first()
            rows[space.pk] = {
                "space": space,
                "sessions": space.sessions.count(),
                "documents": space.items.filter(
                    removed_at__isnull=True).count(),
                "removed": space.items.filter(
                    removed_at__isnull=False).count(),
                "used": space.used_bytes(),
                "last": last.created_at if last else space.created_at,
            }
        # each branch under its main space, the newest meeting first
        spaces = []
        for row in sorted(rows.values(), key=lambda row: row["last"],
                          reverse=True):
            if row["space"].parent_id in rows:
                continue
            spaces.append(row)
            branches = [other for other in rows.values()
                        if other["space"].parent_id == row["space"].pk]
            for branch in sorted(branches, key=lambda other: (
                    other["space"].created_at), reverse=True):
                branch["branch"] = True
                spaces.append(branch)
        response = render(request, "spaces/group.html", {
            "group": group, "spaces": spaces,
            "groups": groups_of(request.user),
        })
        response["Referrer-Policy"] = "same-origin"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response


class ItemSessionView(SpaceView):
    """Files a document in a session, so it is part of its history."""

    def post(self, request, pk):
        item = self.get_item(pk)
        session = self.session_of(self.body().get("session"))
        if session is None:
            return error(_("There is no such session."))
        item.session = session
        item.save(update_fields=["session"])
        self.log("item_filed", item.title, session=session, item=item)
        return json_response({"item": item.serialize()})


class ItemFileView(SpaceView):
    """
    The only way to a stored file. The browser must never run what a guest
    uploaded: only images and PDFs can be shown, and nothing can be sniffed
    into something else. A PDF gets no sandbox, because Chrome and Firefox
    do not open their viewer in a sandboxed document.
    """

    def get(self, request, pk):
        item = self.get_item(pk, removed=True)
        if not item.file:
            raise Http404

        if settings.SPACE_FILES_ACCEL:
            response = HttpResponse(content_type=item.mime)
            response["X-Accel-Redirect"] = (
                settings.SPACE_FILES_ACCEL + item.file.name)
        else:
            response = StreamingHttpResponse(FileWrapper(item.file.file),
                                             content_type=item.mime)
            response["Content-Length"] = item.size

        inline = item.is_inline() and "download" not in request.GET
        response["Content-Disposition"] = "%s; filename*=UTF-8''%s" % (
            "inline" if inline else "attachment",
            urllib.quote(item.filename.encode("utf-8"), safe=""))
        response["X-Content-Type-Options"] = "nosniff"
        if item.mime != "application/pdf":
            response["Content-Security-Policy"] = (
                "sandbox; default-src 'none'; img-src 'self' data:; "
                "style-src 'unsafe-inline'")
        return response


class ChatListView(SpaceView):
    def get(self, request):
        messages = (self.space.messages
                    .prefetch_related("items__categories", "items__space"))
        get = request.GET
        if get.get("q"):
            messages = messages.filter(
                Q(text__icontains=get["q"]) |
                Q(items__title__icontains=get["q"])).distinct()
        if get.get("kind"):
            messages = messages.filter(items__kind=get["kind"]).distinct()
        if get.get("category"):
            messages = messages.filter(
                items__categories__name=get["category"]).distinct()
        if get.get("person"):
            messages = messages.filter(author_name=get["person"])
        if get.get("after", "").isdigit():
            messages = messages.filter(pk__gt=int(get["after"]))
            page = list(messages[:PAGE_SIZE])
        else:
            page = list(messages.order_by("-id")[:PAGE_SIZE])[::-1]
        return json_response({"messages": [m.serialize() for m in page]})


class ChatPostView(SpaceView):
    def post(self, request):
        data = self.body()
        text = data.get("text")
        if not isinstance(text, basestring) or not text.strip():
            return error(_("The message is empty."))
        if len(text) > MAX_CHAT_TEXT:
            return error(_("The message is too long."), 413)
        if over_limit(request, "chat", settings.SPACE_MESSAGES_PER_HOUR):
            return error(_("Too many messages. Wait a little."), 429)

        text = text.strip()
        name = self.visitor_name(data.get("name"))
        session = self.session_of(data.get("session"))
        message = ChatMessage.objects.create(
            space=self.space, session=session, author=request.user,
            author_name=name, text=text)

        # a link in a message also goes to the library; KLAP never opens it
        for url in set(url.rstrip(".,;:!?)") for url in LINK.findall(text)):
            if len(url) > 2000 or not valid_link(url):
                continue
            item = self.space.items.filter(url=url,
                                           removed_at__isnull=True).first()
            if item is None:
                item = Item.objects.create(
                    space=self.space, session=session, author=request.user,
                    author_name=name, kind=URL, source=SOURCE_CHAT, url=url,
                    title=categorize.host_of(url),
                    suggested=self.suggestions(url=url))
                item.snapshot(request.user, name)
                self.log("item_added", item.title, session=session, item=item,
                         name=name)
            message.items.add(item)
        return json_response({"message": message.serialize()})


class PadView(SpaceView):
    """
    The notes of a session. The relay keeps nothing, so one browser sends the
    merged state here from time to time. Only the browsers can merge it.
    """

    def get(self, request, pk):
        revision = self.get_session(pk).pad_revisions.first()
        return json_response({
            "state": base64.b64encode(bytes(revision.state)) if revision
            else None,
            "text": revision.text if revision else u"",
        })

    def post(self, request, pk):
        session = self.get_session(pk)
        text = request.POST.get("text", "")
        try:
            state = base64.b64decode(request.POST.get("state", ""))
        except (TypeError, binascii.Error):
            return error("invalid state")
        if not state:
            return error("invalid state")
        if len(state) > MAX_PAD_STATE or len(text) > settings.SPACE_MAX_TEXT:
            return error(_("The notes are too long."), 413)
        board = request.POST.get("board", "")
        if len(board) > MAX_BOARD:
            return error(_("The board is too big."), 413)
        slots = request.POST.get("slots", "")
        if len(slots) > MAX_PAD_STATE:
            return error(_("The notes are too long."), 413)
        if slots:
            try:
                parsed = json.loads(slots)
                if not isinstance(parsed, dict) or not all(
                        isinstance(value, basestring)
                        for value in parsed.values()):
                    raise ValueError
            except ValueError:
                return error("invalid slots")
        if board:
            try:
                if not isinstance(json.loads(board), dict):
                    raise ValueError
            except ValueError:
                return error("invalid board")

        latest = session.pad_revisions.first()
        if latest is not None:
            recent = now() - latest.created_at < timedelta(
                seconds=MIN_PAD_SAVE_SECONDS)
            if (latest.text == text and latest.board == board and
                    latest.slots == slots):
                return json_response({"saved": False})
            if recent:
                return json_response({"saved": False, "soon": True})
        PadRevision.objects.create(session=session, text=text, state=state,
                                   board=board, slots=slots)
        return json_response({"saved": True})


class PadRevisionsView(SpaceView):
    def get(self, request, pk):
        revisions = (self.get_session(pk).pad_revisions
                     .defer("state", "text", "board", "slots")[:500])
        return json_response({"revisions": [
            {"id": revision.pk, "created_at": revision.created_at.isoformat()}
            for revision in revisions]})


class PadRevisionView(SpaceView):
    def get(self, request, pk, revision):
        found = get_object_or_404(PadRevision, session=self.get_session(pk),
                                  pk=revision)
        return json_response({"text": found.text, "slots": slots_of(found),
                              "created_at": found.created_at.isoformat()})


def file_meeting(space, session, meeting, name, actor=None):
    """
    Adds a meeting summary to the space, or updates the one that came
    before from the same meeting. Returns the item, or None when nothing is different.
    """
    external_id = meeting.get("external_id")
    item = None
    if external_id:
        item = space.items.filter(external_id=external_id).first()
    if item is not None:
        if item.title == meeting["title"] and item.body == meeting["body"]:
            return None
        item.title = meeting["title"][:255]
        item.body = meeting["body"]
        item.removed_at = None
        item.save(update_fields=["title", "body", "removed_at"])
        action = "summary_updated"
    else:
        item = Item.objects.create(
            space=space, session=session, author=actor, author_name=name,
            kind=SUMMARY, source=SOURCE_IMPORT, external_id=external_id,
            title=meeting["title"][:255], body=meeting["body"],
            suggested=json.dumps(categorize.suggest(
                list(space.categories.values_list("name", flat=True)),
                get_language(), title=meeting["title"], body=meeting["body"])))
        action = "summary_imported"
    item.snapshot(actor, name)
    LogEntry.objects.create(space=space, session=item.session, item=item,
                            actor=actor, actor_name=name, action=action,
                            detail=item.title[:500])
    return item


class SummaryImportView(SpaceView):
    """
    A meeting summary from a program on someone's computer (Muesli: its
    Markdown export or the JSON of muesli-cli), dropped or pasted in the
    session. With "preview" it only says what would be filed.
    """

    def post(self, request, pk):
        session = self.get_session(pk)
        data = self.body()
        markdown = data.get("markdown")
        if not isinstance(markdown, basestring) or not markdown.strip():
            return error(_("The text is empty."))
        if len(markdown) > settings.SPACE_MAX_TEXT:
            return error(_("The text is too long."), 413)

        meeting = summary.parse(
            markdown, include_transcript=data.get("transcript") is True)
        if data.get("preview"):
            return json_response({
                "title": meeting["title"],
                "html": render_markdown(meeting["body"]),
                "hasTranscript": meeting["has_transcript"],
            })

        name = self.visitor_name(data.get("name"))
        try:
            with transaction.atomic():
                item = file_meeting(self.space, session, meeting, name,
                                    actor=request.user)
        except IntegrityError:
            item = None  # the same meeting arrived at the same moment
        return json_response({"item": item and item.serialize()})


# ------------------------------------------------- the claim of the space

class SpaceClaimMixin(object):
    """The claim of the space and who keeps which of its reasons."""

    def keeper_of(self):
        """keeper_of(premise): the person keeps this space, and the reason
        was written in it."""
        manages = self.space.can_manage(self.request.user)
        if not manages:
            return lambda premise: False
        added = set(SessionReason.objects.filter(
            session__space=self.space, action="added")
            .values_list("premise_id", flat=True))
        return lambda premise: premise.pk in added

    @staticmethod
    def written_in_a_space(premise):
        return SessionReason.objects.filter(premise=premise,
                                            action="added").exists()

    def may_edit_claim(self, contention):
        from premises.reasons import is_keeper
        return is_keeper(contention, self.request.user) or (
            self.space.owns_claim and
            self.space.can_manage(self.request.user))

    def session_for(self, data):
        session_id = data.get("session")
        if isinstance(session_id, int):
            found = self.space.sessions.filter(pk=session_id).first()
            if found is not None:
                return found
        return self.space.open_session()

    def claim_payload(self, contention, session_id=None):
        from premises.outline import outline
        data = outline(contention, self.request.user,
                       keeper_of=self.keeper_of())
        data["claim"]["mayEdit"] = self.may_edit_claim(contention)
        data["claim"]["ownsClaim"] = self.space.owns_claim
        data["claim"]["mayChange"] = self.space.can_manage(self.request.user)
        marks = {}
        if session_id:
            for mark in SessionReason.objects.filter(
                    session__space=self.space, session_id=session_id):
                marks.setdefault(str(mark.premise_id), [])
                if mark.action not in marks[str(mark.premise_id)]:
                    marks[str(mark.premise_id)].append(mark.action)
        data["marks"] = marks
        return data


class SpaceClaimView(SpaceClaimMixin, SpaceView):
    """
    GET: the claim of the space with all its reasons (premises/outline.py);
    ?rev=N answers {"same": true} when nothing changed; ?session=ID adds
    what that session did. POST {"title"}: a new claim made from the space;
    POST {"url"}: an existing claim of KLAP.
    """

    def get(self, request):
        from premises.reasons import settle_proposals
        contention = self.space.contention
        if contention is None:
            return json_response({"claim": None})
        settle_proposals(contention)
        contention = Contention.objects.get(pk=contention.pk)
        if request.GET.get("rev") == str(contention.revision):
            return json_response({"same": True,
                                  "revision": contention.revision})
        session = request.GET.get("session")
        response = json_response(self.claim_payload(
            contention, int(session) if session and session.isdigit()
            else None))
        response["Cache-Control"] = "no-store"
        return response

    def post(self, request):
        space, data = self.space, self.body()
        if space.contention_id and not space.can_manage(request.user):
            return error(_("Only who keeps the space can change its claim."),
                         403)
        self.visitor_name(data.get("name"))
        address = data.get("url")
        if isinstance(address, basestring) and address.strip():
            path = urlparse(address.strip()).path.rstrip("/")
            slug = path.rsplit("/", 1)[-1]
            contention = Contention.objects.filter(slug=slug).first()
            if contention is None:
                return error(_("There is no claim at this address."), 404)
            space.contention, space.owns_claim = contention, False
        else:
            title = data.get("title")
            if not isinstance(title, basestring) or not title.strip():
                return error(_("Write the claim in one sentence."))
            from i18n.utils import normalize_language_code
            language = normalize_language_code(get_language())
            if language not in settings.AVAILABLE_LANGUAGES:
                language = settings.AVAILABLE_LANGUAGES[0]
            # reachable by its address, not in the lists of KLAP
            contention = Contention.objects.create(
                title=title.strip()[:255], user=request.user,
                language=language, is_published=False)
            space.contention, space.owns_claim = contention, True
        space.save(update_fields=["contention", "owns_claim"])
        self.log("claim_set", contention.title)
        return json_response(self.claim_payload(contention))


class SpaceClaimEditView(SpaceClaimMixin, SpaceView):
    """The words of the claim: {"title", "description"}."""

    def post(self, request):
        from premises.reasons import bump
        from premises.views import move_anchors
        contention = self.space.contention
        if contention is None:
            raise Http404
        if not self.may_edit_claim(contention):
            return error(_("Only who keeps the claim can change its words."),
                         403)
        data = self.body()
        title = data.get("title")
        if isinstance(title, basestring) and title.strip():
            old = contention.title
            contention.title = title.strip()[:255]
            Contention.objects.filter(pk=contention.pk).update(
                title=contention.title)
            # the questions about its words follow the new words
            move_anchors(contention.premises.filter(parent__isnull=True),
                         old, contention.title)
        description = data.get("description")
        if isinstance(description, basestring):
            Contention.objects.filter(pk=contention.pk).update(
                description=description.strip()[:5000])
        bump(contention)
        self.log("claim_edited", contention.title)
        contention = Contention.objects.get(pk=contention.pk)
        return json_response(self.claim_payload(contention))


SESSION_MARK = {"create": "added", "comment": "commented",
                "remove": "removed", "restore": "changed"}


class SpaceReasonView(SpaceClaimMixin, SpaceView):
    """The actions on the reasons of the claim (premises/actions.py)."""

    def get(self, request, action, pk=None):
        if action != "history":
            raise Http404
        return self.post(request, action, pk)

    def post(self, request, action, pk=None):
        from premises.actions import ACTIONS, act
        contention = self.space.contention
        if contention is None or action not in ACTIONS:
            raise Http404
        data = self.body()
        self.visitor_name(data.get("name"))
        status, payload, premise = act(
            request, contention, action, int(pk) if pk else None,
            keeper_of=self.keeper_of(), auto_of=self.written_in_a_space)
        if premise is not None and status < 300:
            mark = SESSION_MARK.get(action)
            if action in ("change", "remove") and \
                    payload.get("done") == "proposed":
                mark = "proposed"
            elif action == "change":
                mark = "changed"
            elif action == "decide" and data.get("accept"):
                mark = "changed"
            session = self.session_for(data)
            if mark and session is not None:
                SessionReason.objects.create(
                    session=session, premise=premise, action=mark,
                    by=request.user)
        return json_response(payload, status=status)
