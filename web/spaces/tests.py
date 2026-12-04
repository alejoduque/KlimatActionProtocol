# -*- coding: utf-8 -*-
import hashlib
import hmac
import json
import re
import shutil
import tempfile
from datetime import timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.urlresolvers import reverse
from django.test import Client, TestCase
from django.test.utils import override_settings
from django.utils.timezone import now

from profiles.models import Profile
from spaces import categorize, filetypes, summary
from spaces.board import board_svg
from spaces.models import (ChatMessage, Item, LogEntry, PadRevision, Session,
                           Space, render_markdown)

PNG = "\x89PNG\r\n\x1a\n" + "\x00" * 32
PDF = "%PDF-1.7\n" + "x" * 32


class SniffTest(TestCase):
    def check(self, content, name):
        upload = SimpleUploadedFile(name, content)
        return filetypes.sniff(upload, name)

    def test_real_types(self):
        self.assertEqual(self.check(PNG, "a.png")[0], "image/png")
        self.assertEqual(self.check(PDF, "a.pdf")[0], "application/pdf")
        self.assertEqual(self.check("# hola", "a.md")[1], "md")

    def test_the_name_does_not_decide(self):
        self.assertIsNone(self.check("<html><script>x</script>", "a.png"))
        self.assertIsNone(self.check("<svg onload=alert(1)>", "a.svg"))
        self.assertIsNone(self.check("<html>x", "a.txt"))
        self.assertIsNone(self.check("MZ\x00\x00", "a.txt"))
        self.assertIsNone(self.check("PK\x03\x04broken", "a.docx"))

    def test_screenshots(self):
        self.assertEqual(filetypes.kind_of("image/png", "photo.png"), "file")
        self.assertEqual(filetypes.kind_of("image/png", "x.png", True),
                         "screenshot")
        self.assertEqual(filetypes.kind_of("image/png", "Screenshot 1.png"),
                         "screenshot")
        self.assertEqual(filetypes.kind_of("application/pdf", "x.pdf"), "pdf")


class CategorizeTest(TestCase):
    def test_host_of_a_link(self):
        self.assertEqual(
            categorize.suggest([], "en", url="https://www.ipcc.ch/report"),
            ["ipcc.ch"])

    def test_stem_matches_existing_category(self):
        found = categorize.suggest([u"Glaciers", u"Finance"], "en",
                                   title=u"The glacier retreat")
        self.assertEqual(found, [u"Glaciers"])

    def test_repeated_words(self):
        found = categorize.suggest([], "es", body=u"agua agua agua "
                                   u"bosque bosque bosque bosque otra")
        self.assertEqual(found, [u"bosque"])


class MarkdownSafetyTest(TestCase):
    def test_no_html_or_script_links(self):
        html = render_markdown(u"<script>alert(1)</script>\n\n"
                               u"[x](javascript:alert(1))\n\n"
                               u"<img src=x onerror=alert(1)>")
        self.assertNotIn(u"<script", html)
        self.assertNotIn(u"javascript:", html)
        self.assertNotIn(u"<img", html)


EXPORT = u"""# Assembly

- ID: `meeting-1`
- Date: 2026-11-10T10:00:00Z
- Series: `s-1`
- Participants: Ana, Luz

## Notes

our note

## Summary

we decided

## Action items

- [ ] call the mayor

## Transcript

Ana: exact words
"""


MUESLI = json.dumps({
    "ok": True, "command": "meetings get",
    "data": {"id": 42, "title": "Reading at the bookshop",
             "startedAt": "2026-12-01T18:00:00Z",
             "formattedNotes": "## Summary\n\nwe read",
             "rawTranscript": "Ana: exact words",
             "notesState": "ready"},
    "meta": {},
})


class SummaryParseTest(TestCase):
    def test_export(self):
        meeting = summary.parse_export(EXPORT)
        self.assertEqual(meeting["title"], u"Assembly")
        self.assertEqual(meeting["external_id"], "meeting-1")
        self.assertTrue(meeting["has_transcript"])
        self.assertIn(u"we decided", meeting["body"])
        self.assertIn(u"Participants: Ana", meeting["body"])
        self.assertNotIn(u"exact words", meeting["body"])
        self.assertNotIn(u"meeting-1", meeting["body"])

    def test_transcript_only_when_asked(self):
        meeting = summary.parse_export(EXPORT, include_transcript=True)
        self.assertIn(u"exact words", meeting["body"])

    def test_muesli_json(self):
        meeting = summary.parse(MUESLI)
        self.assertEqual(meeting["title"], u"Reading at the bookshop")
        self.assertEqual(meeting["external_id"], u"muesli:42")
        self.assertTrue(meeting["has_transcript"])
        self.assertIn(u"we read", meeting["body"])
        self.assertIn(u"2026-12-01", meeting["body"])
        self.assertNotIn(u"exact words", meeting["body"])
        self.assertIn(u"exact words",
                      summary.parse(MUESLI, True)["body"])

    def test_muesli_plain_notes(self):
        meeting = summary.parse(json.dumps(
            {"data": {"id": "7", "formattedNotes": "# Talk\n\nsome notes"}}))
        self.assertEqual(meeting["title"], u"Talk")
        self.assertIn(u"## Notes\n\nsome notes", meeting["body"])
        self.assertFalse(meeting["has_transcript"])

    def test_other_json_is_text(self):
        meeting = summary.parse(u'{"a": 1}')
        self.assertEqual(meeting["title"], summary.DEFAULT_TITLE)
        self.assertIsNone(meeting["external_id"])



class SpaceTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.root = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.root)
        self.override.enable()
        self.addCleanup(shutil.rmtree, self.root)
        self.addCleanup(self.override.disable)
        self.client.get("/spaces/")  # becomes a guest
        self.user = Profile.objects.latest("id")
        self.space = Space.objects.create(name="Assembly", creator=self.user)
        self.token = self.space.token

    def url(self, name, *args):
        if name == "space_detail" and not args:
            return self.space.get_absolute_url()
        return reverse(name, args=(self.space.token,) + args)

    def post(self, url, data=None):
        return self.client.post(url, json.dumps(data or {}),
                                content_type="application/json")

    def upload(self, content=PNG, filename="a.png", **fields):
        fields["file"] = SimpleUploadedFile(filename, content)
        return self.client.post(self.url("space_item_upload"), fields)

    def result(self, response):
        return json.loads(response.content)

    def as_someone_else(self):
        self.client.cookies.clear()
        self.client.get("/spaces/")


class AccessTest(SpaceTestCase):
    def test_wrong_token_is_not_found(self):
        response = self.client.get("/spaces/%s" % ("x" * 22))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get(
            "/spaces/%s/state.json" % ("x" * 22)).status_code, 404)

    def test_page_does_not_leak_the_address(self):
        response = self.client.get(self.url("space_detail"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        self.assertIn("noindex", response["X-Robots-Tag"])

    def test_rotation_ends_the_old_link(self):
        old = self.url("space_detail")
        response = self.post(self.url("space_rotate"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(old).status_code, 404)
        self.assertEqual(
            self.client.get(self.result(response)["url"]).status_code, 200)

    def test_only_the_creator_rotates(self):
        self.as_someone_else()
        self.assertEqual(self.post(self.url("space_rotate")).status_code, 403)

    def test_claims_do_not_take_the_address(self):
        self.assertEqual(self.client.get("/spaces").status_code, 302)
        self.assertEqual(self.client.get("/spaces/").status_code, 200)

    def test_create(self):
        response = self.client.post("/spaces/", {"name": "Bosque"})
        self.assertEqual(response.status_code, 302)
        space = Space.objects.get(name="Bosque")
        self.assertEqual(len(space.token), 22)
        self.assertTrue(LogEntry.objects.filter(
            space=space, action="space_created").exists())

    @override_settings(SPACE_CREATE_PER_HOUR=1)
    def test_create_limit(self):
        self.client.post("/spaces/", {"name": "one"})
        self.assertEqual(
            self.client.post("/spaces/", {"name": "two"}).status_code, 429)


class FileTest(SpaceTestCase):
    def test_upload_and_serve_image(self):
        item = self.result(self.upload())["item"]
        self.assertEqual(item["kind"], "file")
        response = self.client.get(item["file"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertTrue(response["Content-Disposition"].startswith("inline"))
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("sandbox", response["Content-Security-Policy"])
        self.assertEqual("".join(response.streaming_content), PNG)

    def test_text_is_never_inline(self):
        item = self.result(self.upload("# hola", u"ñandú.md"))["item"]
        response = self.client.get(item["file"])
        disposition = response["Content-Disposition"]
        self.assertTrue(disposition.startswith("attachment"))
        self.assertIn("UTF-8''%C3%B1and%C3%BA.md", disposition)
        self.assertIn("sandbox", response["Content-Security-Policy"])

    def test_pdf_can_open_in_the_browser_viewer(self):
        item = self.result(self.upload(PDF, "a.pdf"))["item"]
        self.assertEqual(item["kind"], "pdf")
        response = self.client.get(item["file"])
        self.assertTrue(response["Content-Disposition"].startswith("inline"))
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertFalse(response.has_header("Content-Security-Policy"))

    def test_html_named_png_is_refused(self):
        response = self.upload("<html><script>x</script>", "a.png")
        self.assertEqual(response.status_code, 415)
        self.assertEqual(Item.objects.count(), 0)

    def test_stored_name_is_not_the_given_name(self):
        item = self.result(self.upload(PNG, "../../evil.png"))["item"]
        stored = Item.objects.get(pk=item["id"])
        self.assertEqual(stored.filename, "evil.png")
        self.assertNotIn("evil", stored.file.name)

    @override_settings(SPACE_FILES_ACCEL="/_space_files/")
    def test_nginx_serves_in_production(self):
        item = self.result(self.upload())["item"]
        response = self.client.get(item["file"])
        self.assertTrue(response["X-Accel-Redirect"]
                        .startswith("/_space_files/spaces/"))
        self.assertEqual(response.content, "")

    @override_settings(SPACE_MAX_FILE_BYTES=10)
    def test_file_size_limit(self):
        self.assertEqual(self.upload().status_code, 413)

    @override_settings(SPACE_MAX_BYTES=50)
    def test_space_quota_counts_removed_files(self):
        item = self.result(self.upload())["item"]
        self.post(self.url("space_item_remove", item["id"]))
        self.assertEqual(self.upload().status_code, 413)

    @override_settings(SPACE_UPLOADS_PER_HOUR=1)
    def test_upload_limit(self):
        self.upload()
        self.assertEqual(self.upload().status_code, 429)

    def test_file_of_another_space(self):
        item = self.result(self.upload())["item"]
        other = Space.objects.create(name="other")
        self.assertEqual(self.client.get(
            reverse("space_file", args=[other.token, item["id"]])
        ).status_code, 404)

    def test_removed_file_is_gone(self):
        item = self.result(self.upload())["item"]
        self.post(self.url("space_item_remove", item["id"]))
        # who keeps the space can still open it, to bring it back
        self.assertEqual(self.client.get(item["file"]).status_code, 200)
        self.as_someone_else()
        self.assertEqual(self.client.get(item["file"]).status_code, 404)

    def test_only_author_or_creator_removes(self):
        item = self.result(self.upload())["item"]
        self.as_someone_else()
        self.assertEqual(self.post(
            self.url("space_item_remove", item["id"])).status_code, 403)


class LibraryTest(SpaceTestCase):
    def new_text(self, title=u"Plan", body=u"text"):
        return self.result(self.post(self.url("space_item_new"), {
            "title": title, "body": body}))["item"]

    def test_only_http_links(self):
        for url in ("javascript:alert(1)", "ftp://x.org/", "data:text/html,x"):
            response = self.post(self.url("space_item_new"), {"url": url})
            self.assertEqual(response.status_code, 400)
        item = self.result(self.post(self.url("space_item_new"), {
            "url": "https://www.ipcc.ch/a"}))["item"]
        self.assertEqual(item["title"], "ipcc.ch")
        self.assertEqual(item["suggested"], ["ipcc.ch"])

    def test_history_of_edits(self):
        item = self.new_text()
        url = self.url("space_item", item["id"])
        self.post(url, {"body": u"second", "categories": [u"agua", u"Agua "]})
        self.post(url, {"body": u"second", "categories": [u"agua"]})  # same
        data = self.result(self.client.get(url))
        self.assertEqual(data["item"]["categories"], [u"agua"])
        self.assertEqual([r["body"] for r in data["history"]],
                         [u"second", u"text"])
        self.assertEqual(self.space.categories.count(), 1)

    def test_filters(self):
        self.new_text(title=u"uno")
        two = self.new_text(title=u"dos")
        self.post(self.url("space_item", two["id"]), {"categories": [u"agua"]})
        url = self.url("space_items")
        self.assertEqual(len(self.result(self.client.get(
            url, {"category": u"agua"}))["items"]), 1)
        self.assertEqual(len(self.result(self.client.get(
            url, {"q": u"uno"}))["items"]), 1)
        self.assertEqual(len(self.result(self.client.get(
            url, {"kind": "text"}))["items"]), 2)

    def test_log_page_is_escaped(self):
        self.new_text(title=u"<script>alert(1)</script>")
        response = self.client.get(self.url("space_log"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("<script>alert(1)", response.content)


class SessionTest(SpaceTestCase):
    def start(self, title=u"Monday"):
        return self.result(self.post(self.url("space_session_new"), {
            "title": title}))["session"]

    def test_one_open_session(self):
        one, two = self.start(), self.start(u"other")
        self.assertEqual(one["id"], two["id"])
        self.post(self.url("space_session_end", one["id"]))
        self.assertNotEqual(self.start()["id"], one["id"])

    def test_export(self):
        session = self.start()
        self.post(self.url("space_chat_post"),
                  {"text": u"hola", "session": session["id"]})
        PadRevision.objects.create(session_id=session["id"], text=u"our notes",
                                   state=b"x")
        response = self.client.get(self.url("space_session_export",
                                            session["id"]))
        self.assertIn("attachment", response["Content-Disposition"])
        text = response.content.decode("utf-8")
        self.assertIn(u"# Monday", text)
        self.assertIn(u"our notes", text)
        self.assertIn(u"hola", text)

    def test_session_of_another_space(self):
        session = self.start()
        other = Space.objects.create(name="other")
        self.assertEqual(self.client.get(reverse(
            "space_session_export", args=[other.token, session["id"]])
        ).status_code, 404)

    def test_taking_notes_is_in_the_log(self):
        session = self.start()
        self.post(self.url("space_taking_notes", session["id"]),
                  {"on": True, "name": "Ana"})
        entry = LogEntry.objects.filter(action="notes_on").get()
        self.assertEqual(entry.actor_name, "Ana")


class ChatTest(SpaceTestCase):
    def say(self, text, **extra):
        extra["text"] = text
        return self.post(self.url("space_chat_post"), extra)

    def messages(self, **query):
        return self.result(self.client.get(self.url("space_chat"),
                                           query))["messages"]

    def test_after(self):
        first = self.result(self.say(u"uno"))["message"]
        self.say(u"dos")
        self.assertEqual([m["text"] for m in self.messages(after=first["id"])],
                         [u"dos"])

    def test_file_in_chat(self):
        data = self.result(self.upload(chat="1", caption=u"mira", pasted="1"))
        self.assertEqual(data["message"]["text"], u"mira")
        self.assertEqual(data["message"]["items"][0]["kind"], "screenshot")
        self.assertEqual(data["item"]["source"], "chat")

    def test_links_go_to_the_library_once(self):
        self.say(u"see https://ipcc.ch/a, and javascript:alert(1)")
        self.say(u"again https://ipcc.ch/a")
        self.assertEqual(self.space.items.filter(kind="url").count(), 1)
        self.assertEqual(self.messages()[1]["items"][0]["url"],
                         "https://ipcc.ch/a")

    def test_filter_by_kind_and_person(self):
        self.say(u"plain", name="Ana")
        self.upload(chat="1", name="Luz")
        self.assertEqual(len(self.messages(kind="file")), 1)
        self.assertEqual([m["author"] for m in self.messages(person="Luz")],
                         ["Luz"])

    def test_removed_item_leaves_the_message(self):
        data = self.result(self.upload(chat="1"))
        self.post(self.url("space_item_remove", data["item"]["id"]))
        self.assertEqual(self.messages()[0]["items"], [])

    def test_empty_and_long(self):
        self.assertEqual(self.say(u"  ").status_code, 400)
        self.assertEqual(self.say(u"x" * 4001).status_code, 413)

    def test_guest_name_is_kept(self):
        self.say(u"hola", name=u"Ana")
        self.assertEqual(ChatMessage.objects.get().author_name, u"Ana")
        self.assertEqual(Profile.objects.get(pk=self.user.pk).first_name,
                         u"Ana")


    def test_post_over_https(self):
        # over https Django refuses a POST without a Referer, so the page
        # must let the browser send one to KLAP itself
        client = Client(enforce_csrf_checks=True)
        page = client.get(self.url("space_detail"), secure=True)
        token = re.search(r'"csrfToken": "(\w+)"', page.content).group(1)

        def say(**extra):
            return client.post(
                self.url("space_chat_post"), json.dumps({"text": u"hola"}),
                content_type="application/json", secure=True,
                HTTP_X_CSRFTOKEN=token, **extra)

        self.assertEqual(say().status_code, 403)
        self.assertEqual(say(
            HTTP_REFERER="https://testserver" + self.url("space_detail")
        ).status_code, 200)
        self.assertIn('name="referrer" content="same-origin"', page.content)

    def test_name_given_at_the_door(self):
        self.assertNotIn('"named": true', self.client.get(
            self.url("space_detail")).content)
        self.assertEqual(self.post(self.url("space_name")).status_code, 400)
        response = self.post(self.url("space_name"), {"name": u"  Ana  "})
        self.assertEqual(self.result(response)["name"], u"Ana")
        self.assertIn('"named": true', self.client.get(
            self.url("space_detail")).content)


class PadTest(SpaceTestCase):
    def setUp(self):
        super(PadTest, self).setUp()
        self.session = Session.objects.create(space=self.space, title="s")

    def save(self, text, state="AQID", board=None):
        data = {"text": text, "state": state}
        if board is not None:
            data["board"] = board
        return self.result(self.client.post(
            self.url("space_pad", self.session.pk), data))

    def test_a_change_of_the_board_alone_is_saved(self):
        self.save(u"one")
        PadRevision.objects.update(created_at=now() - timedelta(minutes=1))
        board = json.dumps({"cards": {"a": {"kind": "note", "text": "x",
                                            "x": 0, "y": 0}}, "shapes": {}})
        self.assertTrue(self.save(u"one", board=board)["saved"])
        self.assertEqual(self.session.pad_revisions.first().board, board)
        PadRevision.objects.update(created_at=now() - timedelta(minutes=1))
        self.assertFalse(self.save(u"one", board=board)["saved"])

    def test_a_board_that_is_not_json_is_refused(self):
        response = self.client.post(self.url("space_pad", self.session.pk), {
            "text": u"one", "state": "AQID", "board": "<svg>"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.session.pad_revisions.count(), 0)

    def test_round_trip(self):
        self.assertTrue(self.save(u"notas")["saved"])
        data = self.result(self.client.get(
            self.url("space_pad", self.session.pk)))
        self.assertEqual(data["text"], u"notas")
        self.assertEqual(data["state"], "AQID")

    def test_same_text_or_too_soon_adds_nothing(self):
        self.save(u"one")
        self.assertFalse(self.save(u"one")["saved"])
        self.assertFalse(self.save(u"two")["saved"])
        self.assertEqual(self.session.pad_revisions.count(), 1)

    def test_revisions_only_grow(self):
        self.save(u"one")
        PadRevision.objects.update(created_at=now() - timedelta(minutes=1))
        self.save(u"two")
        listing = self.result(self.client.get(
            self.url("space_pad_revisions", self.session.pk)))["revisions"]
        self.assertEqual(len(listing), 2)
        old = self.result(self.client.get(self.url(
            "space_pad_revision", self.session.pk, listing[1]["id"])))
        self.assertEqual(old["text"], u"one")

    def test_bad_state(self):
        response = self.client.post(self.url("space_pad", self.session.pk),
                                    {"text": u"x", "state": ""})
        self.assertEqual(response.status_code, 400)


class SummaryImportTest(SpaceTestCase):
    def setUp(self):
        super(SummaryImportTest, self).setUp()
        self.session = Session.objects.create(space=self.space, title="s")
        self.import_url = self.url("space_summary_import", self.session.pk)

    def test_preview_saves_nothing(self):
        data = self.result(self.post(self.import_url, {
            "markdown": EXPORT, "preview": True}))
        self.assertEqual(data["title"], u"Assembly")
        self.assertTrue(data["hasTranscript"])
        self.assertNotIn(u"exact words", data["html"])
        self.assertEqual(Item.objects.count(), 0)

    def test_transcript_out_by_default(self):
        self.post(self.import_url, {"markdown": EXPORT})
        item = Item.objects.get()
        self.assertEqual((item.kind, item.source, item.session_id),
                         ("summary", "import", self.session.pk))
        self.assertNotIn(u"exact words", item.body)

    def test_same_meeting_updates_with_history(self):
        self.post(self.import_url, {"markdown": EXPORT})
        self.post(self.import_url, {"markdown": EXPORT})  # nothing new
        self.post(self.import_url,
                  {"markdown": EXPORT.replace(u"we decided", u"we changed")})
        item = Item.objects.get()
        self.assertIn(u"we changed", item.body)
        self.assertEqual(item.revisions.count(), 2)

    def test_muesli_json_again_updates(self):
        self.post(self.import_url, {"markdown": MUESLI})
        self.post(self.import_url,
                  {"markdown": MUESLI.replace("we read", "we read more")})
        item = Item.objects.get()
        self.assertEqual(item.external_id, u"muesli:42")
        self.assertIn(u"we read more", item.body)


class IceTest(TestCase):
    def test_turn_credentials_as_coturn_checks_them(self):
        from main.ice import turn_credentials
        username, credential = turn_credentials("s3cret", 7, 3600, now=1000)
        self.assertEqual(username, "4600:7")
        # coturn (use-auth-secret): base64(hmac-sha1(secret, username))
        import base64
        expected = base64.b64encode(
            hmac.new("s3cret", "4600:7", hashlib.sha1).digest())
        self.assertEqual(credential, expected)

    @override_settings(TURN_SECRET=None, TURN_HOST=None,
                       ICE_SERVERS=[{"urls": ["stun:x.org"]}])
    def test_without_secret_the_setting_is_used(self):
        from main.ice import ice_servers
        self.assertEqual(ice_servers(None), [{"urls": ["stun:x.org"]}])

    @override_settings(TURN_SECRET="s", TURN_HOST="klap.example.org",
                       TURN_TLS=True)
    def test_pages_get_stun_and_turn(self):
        from main.ice import ice_servers
        servers = ice_servers(None)
        self.assertEqual(servers[0]["urls"], ["stun:klap.example.org:3478"])
        self.assertIn("turns:klap.example.org:5349?transport=tcp",
                      servers[1]["urls"])
        self.assertTrue(servers[1]["username"].endswith(":guest"))

    @override_settings(TURN_SECRET="s", TURN_HOST="klap.example.org")
    def test_space_page_has_turn(self):
        self.client.get("/spaces/")
        space = Space.objects.create(name="Call")
        response = self.client.get(space.get_absolute_url())
        self.assertIn("turn:klap.example.org:3478", response.content)


class AddressTest(SpaceTestCase):
    def test_the_name_is_in_the_address(self):
        self.assertEqual(self.space.get_absolute_url(),
                         "/spaces/assembly-%s" % self.token)
        self.assertEqual(self.client.get(
            self.space.get_absolute_url()).status_code, 200)

    def test_old_links_go_to_the_named_address(self):
        for path in ("/spaces/%s" % self.token,
                     "/spaces/an-old-name-%s" % self.token):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response["Location"].endswith(
                "/spaces/assembly-%s" % self.token))

    def test_name_with_accents_and_no_letters(self):
        self.space.name = u"Café Glaciär"
        self.assertEqual(self.space.slug, "cafe-glaciar")
        self.space.name = u"!!!"
        self.assertEqual(self.space.get_absolute_url(),
                         "/spaces/%s" % self.token)

    def test_token_with_dashes(self):
        self.space.token = "-a-b-c-d-e-f-g-h-i-j-k"
        self.space.save()
        response = self.client.get("/spaces/assembly--a-b-c-d-e-f-g-h-i-j-k")
        self.assertEqual(response.status_code, 200)

    def test_rename(self):
        response = self.post(self.url("space_rename"), {"name": u"Para Narra"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.result(response)["url"],
                         "/spaces/para-narra-%s" % self.token)
        self.assertEqual(Space.objects.get(pk=self.space.pk).name, u"Para Narra")
        self.assertTrue(LogEntry.objects.filter(
            space=self.space, action="space_renamed").exists())
        state = self.result(self.client.get(self.url("space_state")))
        self.assertEqual(state["url"], "/spaces/para-narra-%s" % self.token)
        self.assertEqual(self.post(self.url("space_rename"),
                                   {"name": "  "}).status_code, 400)

    def test_token_that_starts_with_zero(self):
        self.space.token = "0" + self.token[1:]
        self.space.save()
        content = self.client.get(self.space.get_absolute_url()).content
        self.assertIn("/spaces/%s/items/{id}" % self.space.token, content)
        self.assertIn("/spaces/%s/sessions/{id}/end" % self.space.token,
                      content)


class RelationTest(SpaceTestCase):
    def test_a_document_takes_a_reason_type(self):
        item = Item.objects.create(space=self.space, kind="text", title="T",
                                   body="x")
        url = self.url("space_item", item.pk)
        self.assertEqual(self.post(url, {"relation": "because"}).status_code,
                         200)
        self.assertEqual(Item.objects.get(pk=item.pk).relation, "because")
        self.assertEqual(self.result(self.client.get(
            self.url("space_items")))["items"][0]["relation"], "because")
        self.assertTrue(LogEntry.objects.filter(action="item_related").exists())
        # back to a plain source
        self.post(url, {"relation": ""})
        self.assertEqual(Item.objects.get(pk=item.pk).relation, "")
        self.assertEqual(self.post(url, {"relation": "nonsense"}).status_code,
                         400)

    def test_page_knows_the_reason_types(self):
        content = self.client.get(self.space.get_absolute_url()).content
        self.assertIn('"class": "however"', content)


class ArchiveTest(SpaceTestCase):
    def setUp(self):
        super(ArchiveTest, self).setUp()
        self.session = self.result(self.post(self.url("space_session_new"), {
            "title": u"Lesung"}))["session"]
        sid = self.session["id"]
        self.picture = self.result(self.upload(
            filename=u"Glaciär photo.png", session=sid))["item"]
        self.text = self.result(self.post(self.url("space_item_new"), {
            "body": u"# Words\n\nwhat we mean", "title": u"Glossary",
            "session": sid}))["item"]
        # a link shared before, and again in this session's chat
        self.post(self.url("space_chat_post"), {"text": "https://ipcc.ch/a"})
        self.post(self.url("space_chat_post"), {
            "text": "again https://ipcc.ch/a", "session": sid})
        gone = self.result(self.post(self.url("space_item_new"), {
            "body": u"secret draft", "title": u"Draft", "session": sid}))["item"]
        self.post(self.url("space_item_remove", gone["id"]))
        PadRevision.objects.create(session_id=sid, state=b"x", text=(
            u"- [Glaciär photo](#doc-%d)\n- [Glossary](#doc-%d)\n"
            u"- [Draft](#doc-%d)\n" % (self.picture["id"], self.text["id"],
                                       gone["id"])))

    def open_zip(self, response):
        import io
        import zipfile
        self.assertEqual(response["Content-Type"], "application/zip")
        return zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content)))

    def test_session_zip_links_work_inside_the_folder(self):
        archive = self.open_zip(self.client.get(
            self.url("space_session_zip", self.session["id"])))
        names = archive.namelist()
        root = names[0].split("/")[0]
        self.assertEqual(root, "assembly-lesung")
        md = archive.read(root + "/session.md").decode("utf-8")
        photo = "files/%d-Glaciar photo.png" % self.picture["id"]
        self.assertIn("(files/%d-Glaciar%%20photo.png)" % self.picture["id"],
                      md)
        self.assertIn(root + "/" + photo, names)
        self.assertEqual(archive.read(root + "/" + photo), PNG)
        self.assertIn("(texts/%d-glossary.md)" % self.text["id"], md)
        self.assertIn(u"what we mean", archive.read(
            root + "/texts/%d-glossary.md" % self.text["id"]).decode("utf-8"))
        # removed: no file, and the line keeps only its title
        self.assertNotIn("secret draft", b"".join(
            archive.read(name) for name in names))
        self.assertIn(u"- Draft", md)
        links = archive.read(root + "/links.md").decode("utf-8")
        self.assertIn("https://ipcc.ch/a", links)

    def test_markdown_alone_has_no_klap_addresses(self):
        md = self.client.get(self.url("space_session_export",
                                      self.session["id"])).content
        self.assertNotIn(self.token, md)
        self.assertIn("https://ipcc.ch/a", md)  # shared again in this session
        self.assertIn(u"Glaciär photo".encode("utf-8"), md)

    def test_space_zip_and_removed_only_for_managers(self):
        archive = self.open_zip(self.client.get(self.url("space_zip")))
        self.assertTrue(any(name.endswith("/removed/removed.md")
                            for name in archive.namelist()))
        self.as_someone_else()
        archive = self.open_zip(self.client.get(self.url("space_zip")))
        self.assertFalse(any("/removed/" in name
                             for name in archive.namelist()))
        self.assertTrue(any(name.endswith("-lesung.md")
                            for name in archive.namelist()))

    def test_purged_file_is_skipped(self):
        item = Item.objects.get(pk=self.picture["id"])
        item.file.delete(save=False)
        item.file = None
        item.save()
        archive = self.open_zip(self.client.get(
            self.url("space_session_zip", self.session["id"])))
        self.assertFalse(any("/files/" in name for name in archive.namelist()))


class BoardTest(SpaceTestCase):
    def board(self, cards=None, shapes=None):
        return json.dumps({"cards": cards or {}, "shapes": shapes or {}})

    def test_empty_board_is_nothing(self):
        self.assertEqual(board_svg(""), u"")
        self.assertEqual(board_svg(self.board()), u"")
        self.assertEqual(board_svg("not json"), u"")
        self.assertEqual(board_svg("[1, 2]"), u"")

    def test_words_are_escaped_and_bad_numbers_dropped(self):
        svg = board_svg(self.board(
            cards={"a": {"kind": "note", "text": u"<script>alert(1)</script>",
                         "x": 10, "y": 10},
                   "b": {"kind": "note", "text": "lost", "x": "NaN", "y": 0},
                   "c": {"kind": "note", "text": "big", "x": 1e9, "y": 0}},
            shapes={"s": {"tool": "text", "pts": [0, 0],
                          "text": u'"><g onload="x">'},
                    "t": {"tool": "line", "pts": [0, 0, "x", 1]},
                    "u": {"tool": "box", "pts": [0, 0, 40, 40],
                          "onclick": "x"}}))
        self.assertTrue(svg.startswith(u"<svg"))
        self.assertNotIn(u"<script", svg)
        self.assertIn(u"&lt;script&gt;", svg)
        self.assertNotIn(u"onload", svg.replace(u"onload=&quot;", u""))
        self.assertNotIn(u"onclick", svg)
        self.assertNotIn(u">lost<", svg)
        self.assertNotIn(u">big<", svg)
        self.assertEqual(svg.count(u"<rect"), 3)  # the paper, a card, a box

    def test_document_cards_take_their_title_and_line_from_the_space(self):
        item = Item.objects.create(space=self.space, kind="text",
                                   title=u"Real title", relation="but")
        svg = board_svg(self.board(
            cards={"a": {"kind": "doc", "item": item.pk, "title": "old",
                         "x": 0, "y": 0},
                   "b": {"kind": "note", "text": "idea", "x": 400, "y": 0}},
            shapes={"s": {"tool": "arrow", "pts": [0, 0, 1, 1], "from": "a",
                          "to": "b", "rel": "but"}}), {item.pk: item})
        self.assertIn(u"Real title", svg)
        self.assertNotIn(u">old<", svg)
        self.assertIn(u'marker-end="url(#board-head)"', svg)
        self.assertIn(u'stroke-width="5"', svg)  # the double line of "but"

    def test_zip_and_print_have_the_board(self):
        session = Session.objects.create(space=self.space, title=u"Board day")
        PadRevision.objects.create(
            session=session, state=b"x", text=u"but: no",
            board=self.board(cards={"a": {"kind": "note", "text": u"idea <1>",
                                          "x": 0, "y": 0}}))
        import io
        import zipfile
        response = self.client.get(self.url("space_session_zip", session.pk))
        archive = zipfile.ZipFile(io.BytesIO(b"".join(
            response.streaming_content)))
        root = archive.namelist()[0].split("/")[0]
        self.assertIn(u"idea &lt;1&gt;", archive.read(
            root + "/board.svg").decode("utf-8"))
        self.assertIn(u"](board.svg)", archive.read(
            root + "/session.md").decode("utf-8"))

        page = self.client.get(self.url("space_session_print", session.pk))
        self.assertEqual(page.status_code, 200)
        self.assertIn(u"idea &lt;1&gt;", page.content.decode("utf-8"))
        self.assertIn(u"but: no", page.content.decode("utf-8"))
        self.assertIn('name="robots" content="noindex, nofollow"', page.content)
        self.assertNotIn(self.token, page.content)
        self.assertNotIn(u"](board.svg)", page.content.decode("utf-8"))

    def test_print_needs_the_link(self):
        session = Session.objects.create(space=self.space, title=u"x")
        url = self.url("space_session_print", session.pk)
        self.assertEqual(self.client.get(
            url.replace(self.token, "A" * 22)).status_code, 404)


class GroupTest(SpaceTestCase):
    def setUp(self):
        super(GroupTest, self).setUp()
        from django.contrib.auth.models import Group
        self.group = Group.objects.create(name="ParaNarra")
        self.keeper = Profile.objects.create_user("keeper", "k@example.org",
                                                  "pw")
        self.keeper.groups.add(self.group)
        self.item = self.result(self.post(self.url("space_item_new"), {
            "body": u"our glossary", "title": u"Glossary"}))["item"]
        self.post(self.url("space_item_remove", self.item["id"]))

    def as_keeper(self):
        self.client = Client()
        self.assertTrue(self.client.login(username="keeper", password="pw"))

    def test_removed_is_gone_for_guests(self):
        self.as_someone_else()
        self.assertEqual(self.client.get(
            self.url("space_item", self.item["id"])).status_code, 404)
        self.assertEqual(self.result(self.client.get(
            self.url("space_items") + "?removed=1"))["items"], [])
        self.assertEqual(self.post(self.url(
            "space_item_restore", self.item["id"])).status_code, 403)

    def test_member_of_the_group_brings_it_back(self):
        self.space.group = self.group
        self.space.save()
        self.as_keeper()
        listed = self.result(self.client.get(
            self.url("space_items") + "?removed=1"))["items"]
        self.assertEqual([i["id"] for i in listed], [self.item["id"]])
        self.assertTrue(listed[0]["removed"])
        self.assertEqual(self.client.get(
            self.url("space_item", self.item["id"])).status_code, 200)
        self.assertEqual(self.post(self.url(
            "space_item_restore", self.item["id"])).status_code, 200)
        self.assertIsNone(Item.objects.get(pk=self.item["id"]).removed_at)
        self.assertTrue(LogEntry.objects.filter(action="item_restored").exists())

    def test_member_keeps_a_space_and_finds_it_again(self):
        self.as_keeper()
        self.assertEqual(self.post(self.url("space_group"),
                                   {"group": self.group.pk}).status_code, 200)
        self.assertEqual(Space.objects.get(pk=self.space.pk).group, self.group)
        page = self.client.get("/spaces/group/%d/" % self.group.pk)
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.space.get_absolute_url(), page.content)

    def test_others_cannot_take_or_see_the_group(self):
        self.space.group = self.group
        self.space.save()
        self.as_someone_else()
        self.assertEqual(self.post(self.url("space_group"),
                                   {"group": self.group.pk}).status_code, 403)
        self.assertEqual(self.post(self.url("space_group"),
                                   {"group": None}).status_code, 403)
        self.assertEqual(self.client.get(
            "/spaces/group/%d/" % self.group.pk).status_code, 404)
        self.assertNotIn(self.token, self.client.get(
            "/spaces/group/%d/" % self.group.pk).content)

    def test_new_space_for_the_group(self):
        self.as_keeper()
        self.client.post("/spaces/", {"name": u"Lesung", "group": self.group.pk})
        self.assertEqual(Space.objects.get(name=u"Lesung").group, self.group)

    def test_command(self):
        from django.core.management import call_command
        from django.utils.six import StringIO
        out = StringIO()
        call_command("space_group", "ParaNarra", add=["keeper"],
                     keep=[self.token], stdout=out)
        self.assertEqual(Space.objects.get(pk=self.space.pk).group, self.group)
        self.assertIn("keeper", out.getvalue())


class MeetingTest(SpaceTestCase):
    def plan(self, hours=24, length=90, title=u"Lesung, Café; über Gletscher"):
        start = now() + timedelta(hours=hours)
        return self.post(self.url("space_meeting_new"), {
            "title": title, "note": u"Bring a book",
            "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(minutes=length)).isoformat()})

    def test_plan_and_calendars(self):
        response = self.plan()
        self.assertEqual(response.status_code, 200)
        meeting = self.result(response)["meeting"]
        self.assertTrue(meeting["google"].startswith(
            "https://calendar.google.com/calendar/render?action=TEMPLATE"))
        self.assertIn("dates=", meeting["google"])
        state = self.result(self.client.get(self.url("space_state")))
        self.assertEqual(state["meetings"][0]["id"], meeting["id"])

        ics = self.client.get(meeting["ics"])
        self.assertEqual(ics["Content-Type"], "text/calendar; charset=utf-8")
        body = ics.content
        self.assertTrue(body.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(body.endswith("END:VCALENDAR\r\n"))
        self.assertIn("SUMMARY:Lesung\\, Caf\xc3\xa9\; \xc3\xbcber Gletscher",
                      body)
        self.assertIn("UID:meeting-%d@" % meeting["id"], body)
        for line in body.split("\r\n"):
            self.assertLessEqual(len(line), 75)
        self.assertRegexpMatches(body, r"DTSTART:\d{8}T\d{6}Z")
        # the feed of the space, unfolded, has the link of the space
        feed = self.client.get(self.url("space_calendar")).content
        self.assertIn(self.token, feed.replace("\r\n ", ""))

    def test_not_valid(self):
        self.assertEqual(self.plan(length=0).status_code, 400)
        self.assertEqual(self.plan(length=60 * 30).status_code, 400)
        self.assertEqual(self.plan(hours=-5).status_code, 400)
        self.assertEqual(self.post(self.url("space_meeting_new"), {
            "title": "x", "starts_at": "2026-12-01T10:00:00",
            "ends_at": "2026-12-01T11:00:00"}).status_code, 400)  # no zone

    def test_a_due_meeting_becomes_the_session(self):
        meeting = self.result(self.plan(hours=0.5))["meeting"]
        session = self.result(self.post(self.url("space_session_new"), {
            "title": "", "meeting": meeting["id"]}))["session"]
        self.assertEqual(session["title"], u"Lesung, Café; über Gletscher")
        from spaces.models import Meeting
        self.assertEqual(Meeting.objects.get(pk=meeting["id"]).session_id,
                         session["id"])
        md = self.client.get(self.url("space_session_export",
                                      session["id"])).content.decode("utf-8")
        self.assertIn(u"planned", md)

    def test_a_later_meeting_does_not_start(self):
        meeting = self.result(self.plan(hours=30))["meeting"]
        self.post(self.url("space_session_new"), {"meeting": meeting["id"]})
        from spaces.models import Meeting
        self.assertIsNone(Meeting.objects.get(pk=meeting["id"]).session_id)

    def test_remove(self):
        meeting = self.result(self.plan())["meeting"]
        self.post(self.url("space_meeting_remove", meeting["id"]))
        self.assertEqual(self.result(self.client.get(
            self.url("space_state")))["meetings"], [])
        self.assertTrue(LogEntry.objects.filter(
            action="meeting_removed").exists())

    def test_fold_keeps_characters_whole(self):
        from spaces.calendar import fold
        line = u"DESCRIPTION:" + u"é" * 80
        folded = fold(line)
        for part in folded.split(b"\r\n"):
            self.assertLessEqual(len(part), 75)
            part.decode("utf-8")  # no broken character
        self.assertEqual(folded.replace(b"\r\n ", b"").decode("utf-8"), line)


class DoorAndBranchesTest(SpaceTestCase):
    """ParaNarra: one shared password, a main space, a space per meeting."""

    def setUp(self):
        super(DoorAndBranchesTest, self).setUp()
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from spaces.models import GroupDoor
        self.group = Group.objects.create(name="ParaNarra")
        call_command("space_group", "ParaNarra", door="paranarra",
                     password="door-secret-1", main=self.token,
                     stdout=open("/dev/null", "w"))
        self.door = GroupDoor.objects.get()
        self.space = Space.objects.get(pk=self.space.pk)
        self.as_someone_else()
        self.guest = Profile.objects.latest("id")

    def enter(self, password, name=u"Luz", path="/paranarra"):
        return self.client.post(path, {"password": password, "name": name})

    def test_password_is_kept_as_a_hash(self):
        self.assertNotIn("door-secret-1", self.door.password)
        self.assertTrue(self.space.branches_on)
        self.assertEqual(self.space.group, self.group)

    def test_right_password_joins_the_group_with_own_name(self):
        self.assertFalse(self.space.can_manage(self.guest))
        response = self.enter("door-secret-1")
        self.assertRedirects(response, self.space.get_absolute_url())
        guest = Profile.objects.get(pk=self.guest.pk)
        self.assertEqual(guest.first_name, u"Luz")
        self.assertTrue(self.space.can_manage(guest))
        # the next visit goes straight in
        self.assertRedirects(self.client.get("/paranarra"),
                             self.space.get_absolute_url())

    def test_wrong_password(self):
        response = self.enter("paranarra")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.space.can_manage(
            Profile.objects.get(pk=self.guest.pk)))

    def test_too_many_tries(self):
        for _ in range(10):
            self.enter("nope", path="/spaces/door/paranarra/")
        self.assertEqual(self.enter("door-secret-1").status_code, 429)

    def plan(self, space=None, title=u"Reading"):
        start = now() + timedelta(days=3)
        return self.post(reverse("space_meeting_new", args=[
            (space or self.space).token]), {
            "title": title, "starts_at": start.isoformat(),
            "ends_at": (start + timedelta(hours=2)).isoformat()})

    def test_a_meeting_in_the_main_space_gets_its_own_space(self):
        self.enter("door-secret-1")
        meeting = self.result(self.plan())["meeting"]
        branch = Space.objects.get(parent=self.space)
        self.assertEqual(meeting["branch"]["url"], branch.get_absolute_url())
        self.assertTrue(branch.name.startswith(u"Reading :: "))
        self.assertEqual(branch.group, self.group)
        # the calendars send people to the branch
        self.assertIn(branch.token, meeting["google"])
        ics = self.client.get(meeting["ics"]).content.replace("\r\n ", "")
        self.assertIn(branch.token, ics)
        # the branch has the meeting too, and a way back for members
        self.assertEqual(branch.meetings.get().title, u"Reading")
        page = self.client.get(branch.get_absolute_url())
        self.assertIn(self.space.get_absolute_url(), page.content)
        # the group page shows it under the main space
        group_page = self.client.get(reverse("space_group_list",
                                             args=[self.group.pk]))
        self.assertIn(branch.name.encode("utf-8"), group_page.content)

    def test_no_way_back_for_a_guest_of_the_branch_only(self):
        self.enter("door-secret-1")
        self.plan()
        branch = Space.objects.get(parent=self.space)
        self.as_someone_else()
        page = self.client.get(branch.get_absolute_url())
        self.assertNotIn(str(self.space.token), page.content)

    def test_an_ordinary_space_makes_no_branch(self):
        other = Space.objects.create(name="Other")
        self.plan(space=other)
        self.assertFalse(Space.objects.filter(parent=other).exists())


class ClaimInSpaceTest(SpaceTestCase):
    """The claim of a space and its reasons, from the notes."""

    def setUp(self):
        super(ClaimInSpaceTest, self).setUp()
        self.creator = self.user
        self.session = Session.objects.create(space=self.space, title="s")

    def claim(self, **params):
        return self.result(self.client.get(self.url("space_claim"), params))

    def reason(self, action, pk=None, **data):
        data.setdefault("session", self.session.pk)
        name = "space_reason_on" if pk else "space_reason"
        args = (action, pk) if pk else (action,)
        response = self.post(self.url(name, *args), data)
        return response.status_code, self.result(response)

    def test_a_space_makes_its_claim_unlisted(self):
        from premises.models import Contention
        self.assertIsNone(self.claim()["claim"])
        data = self.result(self.post(self.url("space_claim"),
                                     {"title": u"Rivers are persons"}))
        self.assertEqual(data["claim"]["title"], u"Rivers are persons")
        self.assertTrue(data["claim"]["mayEdit"])
        contention = Contention.objects.get(title=u"Rivers are persons")
        self.assertFalse(contention.is_published)
        space = Space.objects.get(pk=self.space.pk)
        self.assertEqual(space.contention, contention)
        self.assertTrue(space.owns_claim)
        # someone else with the link cannot change it any more
        self.as_someone_else()
        response = self.post(self.url("space_claim"), {"title": u"other"})
        self.assertEqual(response.status_code, 403)
        response = self.post(self.url("space_claim_edit"), {"title": u"x"})
        self.assertEqual(response.status_code, 403)

    def test_link_an_existing_claim_by_its_address(self):
        from premises.models import Contention
        owner = Profile.objects.create(username="owner")
        contention = Contention.objects.create(
            title=u"Soil is alive", user=owner, language="en",
            is_published=True)
        data = self.result(self.post(self.url("space_claim"), {
            "url": "https://klap.example.org/%s" % contention.slug}))
        self.assertEqual(data["claim"]["id"], contention.pk)
        self.assertFalse(data["claim"]["mayEdit"])  # not its owner
        self.assertEqual(self.post(self.url("space_claim"), {
            "url": "https://klap.example.org/nothing-here"}).status_code, 404)

    def test_reasons_from_the_notes_are_marked_and_kept_by_the_space(self):
        from premises.models import Premise, Proposal, SUPPORT, OBJECTION
        self.post(self.url("space_claim"), {"title": u"Rivers are persons"})
        self.as_someone_else()  # a guest writes a reason
        status, data = self.reason("create", premise_type=SUPPORT,
                                   text=u"they carry life")
        self.assertEqual(status, 201)
        reason = data["reason"]
        self.assertEqual(self.claim(session=self.session.pk)["marks"],
                         {str(reason["id"]): ["added"]})
        # a second guest proposes a change: it may be taken by itself later
        self.as_someone_else()
        status, data = self.reason("change", reason["id"], version=0,
                                   text=u"they carry all life")
        self.assertEqual(data["done"], "proposed")
        self.assertTrue(Proposal.objects.get(pk=data["proposal"]["id"]).auto)
        self.assertEqual(self.claim(session=self.session.pk)["marks"][
            str(reason["id"])], ["added", "proposed"])
        # the keeper of the space (who made it) changes it directly
        self.client.cookies.clear()
        self.client.force_login(self.creator) if hasattr(
            self.client, "force_login") else None
        premise = Premise.objects.get(pk=reason["id"])
        from premises import reasons
        done, _ = reasons.edit_reason(
            premise, self.creator, {"text": u"rivers carry life",
                                    "version": 0},
            keeper=True)
        self.assertEqual(done, "applied")

    def test_reasons_of_another_claim_are_not_found(self):
        from premises.models import Contention, Premise, SUPPORT
        self.post(self.url("space_claim"), {"title": u"Mine"})
        owner = Profile.objects.create(username="owner")
        other = Contention.objects.create(title=u"Other", user=owner,
                                          language="en")
        premise = Premise.objects.create(argument=other, user=owner,
                                         premise_type=SUPPORT, text=u"x")
        status, _ = self.reason("change", premise.pk, version=0, text=u"y")
        self.assertEqual(status, 404)

    def test_title_change_moves_the_questions_about_its_words(self):
        from premises.models import Premise, SEMANTIC
        self.post(self.url("space_claim"), {"title": u"Rivers are persons"})
        status, data = self.reason("create", premise_type=SEMANTIC,
                                   text=u"legal persons?",
                                   anchor={"text": u"persons"})
        self.assertEqual(status, 201)
        self.post(self.url("space_claim_edit"),
                  {"title": u"All rivers are persons"})
        premise = Premise.objects.get(pk=data["reason"]["id"])
        self.assertEqual((premise.anchor_start, premise.anchor_text),
                         (3, u"persons"))

    def test_same_revision_answers_same(self):
        self.post(self.url("space_claim"), {"title": u"Rivers are persons"})
        revision = self.claim()["claim"]["revision"]
        self.assertTrue(self.claim(rev=revision)["same"])

    def test_exports_have_the_claim_with_notes_between_reasons(self):
        import json as _json
        from premises.models import OBJECTION, SUPPORT
        self.post(self.url("space_claim"), {"title": u"Rivers are persons"})
        status, data = self.reason("create", premise_type=SUPPORT,
                                   text=u"they carry life")
        first = data["reason"]["id"]
        status, data = self.reason("create", premise_type=OBJECTION,
                                   text=u"they cannot speak", parent=first,
                                   anonymous=True)
        second = data["reason"]["id"]
        self.reason("comment", first, text=u"says who?")
        self.reason("signal", first, kind="agree")
        PadRevision.objects.create(
            session=self.session, state=b"x", text=u"all",
            slots=_json.dumps({"notes": u"we met at the river",
                               "notes:%d" % first: u"water is a commons",
                               "notes:999": u"from a removed reason"}))
        md = self.client.get(self.url("space_session_export",
                                      self.session.pk)).content.decode("utf-8")
        claim = md.index(u"## Rivers are persons")
        self.assertTrue(claim < md.index(u"we met at the river") <
                        md.index(u"they carry life") <
                        md.index(u"water is a commons") <
                        md.index(u"they cannot speak"))
        self.assertIn(u"[new in this session]", md)
        self.assertIn(u"  - **but** (someone)", md)  # without a name
        self.assertIn(u"> says who?", md)
        self.assertIn(u"agree 1", md)
        self.assertIn(u"from a removed reason", md)
        page = self.client.get(self.url("space_session_print",
                                        self.session.pk)).content.decode("utf-8")
        self.assertIn(u"water is a commons", page)
