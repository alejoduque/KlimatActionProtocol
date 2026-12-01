# -*- coding: utf-8 -*-
import json

from django.core.urlresolvers import reverse
from django.test import TestCase
from django.test.utils import override_settings

from premises.models import (Contention, Premise, SUPPORT, OBJECTION,
                             OPPOSITION, CONTINUATION, SEMANTIC)
from premises.views import replay_tbt
from profiles.models import Profile


class ReplayTBTTest(TestCase):
    def test_applies_edits_in_order(self):
        recording = [[0, 0, 0, u"climate"], [120, 7, 0, u" justice"],
                     [300, 0, 1, u"C"]]
        self.assertEqual(replay_tbt(recording), u"Climate justice")

    def test_rejects_malformed_entries(self):
        self.assertIsNone(replay_tbt([[0, 0, 0]]))
        self.assertIsNone(replay_tbt([[0, 5, 0, u"x"]]))  # past the end
        self.assertIsNone(replay_tbt([[0, 0, 2, u"x"]]))  # deletes nothing
        self.assertIsNone(replay_tbt([[-1, 0, 0, u"x"]]))
        self.assertIsNone(replay_tbt([["0", 0, 0, u"x"]]))


class AssemblyTest(TestCase):
    host = "en.localhost:8000"

    def setUp(self):
        self.author = Profile.objects.create(username="author")
        self.user = Profile.objects.create(username="participant")
        self.user.set_password("secret")
        self.user.save()
        self.contention = Contention.objects.create(
            title=u"Climate justice begins with land as pedagogy",
            user=self.author, language="en", is_published=True)
        self.client.login(username="participant", password="secret")

    def branch(self, contention=None, **data):
        contention = contention or self.contention
        return self.client.post(
            reverse("contention_branch", args=[contention.slug]),
            json.dumps(data), content_type="application/json",
            HTTP_HOST=self.host)

    @override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
    def test_claim_page_carries_the_live_config(self):
        response = self.client.get(
            reverse("contention_detail", args=[self.contention.slug]),
            HTTP_HOST="klap.example.org")
        self.assertEqual(response.status_code, 200)
        config = json.loads(response.context["live_config"])
        self.assertEqual(config["room"], "klap:%s" % self.contention.slug)
        self.assertIn("{id}", config["tbtUrl"])
        self.assertIn("{id}", config["reportUrl"])
        self.assertEqual(len(config["instruments"]), 8)
        self.assertTrue(all(i["help"] for i in config["instruments"]))
        self.assertTrue(config["fallacies"])
        self.assertContains(response, "live-strip")

    @override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
    def test_old_assembly_address_leads_to_the_claim(self):
        response = self.client.get(
            reverse("contention_assembly", args=[self.contention.slug]),
            HTTP_HOST="klap.example.org")
        self.assertEqual(response.status_code, 301)
        self.assertTrue(response["Location"].endswith(
            "/%s" % self.contention.slug))

    @override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
    def test_tree_fragment_for_the_live_map(self):
        Premise.objects.create(argument=self.contention, user=self.author,
                               premise_type=SUPPORT, text=u"soil teaches")
        response = self.client.get(
            reverse("contention_detail", args=[self.contention.slug]),
            {"partial": "tree"}, HTTP_HOST="klap.example.org")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<ul class="tree" data-level="1">')
        self.assertContains(response, "soil teaches")
        self.assertNotContains(response, "<html")

    @override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
    def test_new_reason_page_opens_the_live_map(self):
        parent = Premise.objects.create(
            argument=self.contention, user=self.author,
            premise_type=SUPPORT, text=u"a")
        url = reverse("new_premise", args=[self.contention.slug])
        response = self.client.get(url, HTTP_HOST="klap.example.org")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith(
            "/%s?add=root" % self.contention.slug))
        response = self.client.get(
            reverse("insert_premise", args=[self.contention.slug, parent.pk]),
            HTTP_HOST="klap.example.org")
        self.assertTrue(response["Location"].endswith("?add=%s" % parent.pk))

    @override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
    def test_the_form_still_works_without_javascript(self):
        url = reverse("new_premise", args=[self.contention.slug])
        response = self.client.get(url, {"form": 1}, HTTP_HOST="klap.example.org")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="text"')
        response = self.client.post(url, {"premise_type": SUPPORT,
                                          "text": u"from the form"},
                                    HTTP_HOST="klap.example.org")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Premise.objects.filter(text=u"from the form").exists())

    def test_report_answers_json_for_the_live_map(self):
        premise = Premise.objects.create(
            argument=self.contention, user=self.author,
            premise_type=SUPPORT, text=u"a")
        url = reverse("report_premise", args=[self.contention.slug, premise.pk])
        response = self.client.post(
            url, {"fallacy_type": "AppealToAuthority", "reason": u"only a title"},
            HTTP_HOST=self.host, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(premise.reports.count(), 1)
        response = self.client.post(
            url, {"fallacy_type": "AppealToAuthority", "reason": u"again"},
            HTTP_HOST=self.host, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 400)
        self.assertIn("errors", json.loads(response.content))

    def test_creates_main_premise_and_keeps_the_recording(self):
        recording = [[400, 0, 0, u"we learn"], [90, 8, 0, u" from soil"]]
        response = self.branch(premise_type=SUPPORT, text=u"we learn from soil",
                               tbt=recording, name=u"Ana")
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        premise = Premise.objects.get(pk=body["id"])
        self.assertIsNone(premise.parent)
        self.assertEqual(json.loads(premise.tbt), recording)
        self.assertEqual(body["author"]["name"], u"Ana")
        self.assertTrue(body["has_tbt"])

        tbt = self.client.get(
            reverse("premise_tbt", args=[self.contention.slug, premise.pk]),
            HTTP_HOST=self.host)
        self.assertEqual(json.loads(tbt.content), recording)

    def test_drops_a_recording_that_does_not_produce_the_text(self):
        response = self.branch(premise_type=SUPPORT, text=u"we learn from soil",
                               tbt=[[0, 0, 0, u"something else"]])
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(Premise.objects.get(
            pk=json.loads(response.content)["id"]).tbt)

    def test_semantic_challenge_anchors_a_word_of_the_title(self):
        response = self.branch(premise_type=SEMANTIC,
                               text=u"to cultivate, inhabit, care for",
                               anchor={"start": 5, "end": 6})
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        self.assertEqual(body["anchor"],
                         {"start": 5, "end": 6, "text": u"as pedagogy"})

    def test_semantic_challenge_needs_a_word(self):
        response = self.branch(premise_type=SEMANTIC, text=u"what is land?")
        self.assertEqual(response.status_code, 400)

    def test_anchor_out_of_range_is_refused(self):
        response = self.branch(premise_type=OBJECTION, text=u"no",
                               anchor={"start": 2, "end": 40})
        self.assertEqual(response.status_code, 400)

    def test_anchor_points_into_the_parent_premise(self):
        parent = Premise.objects.create(
            argument=self.contention, user=self.author,
            premise_type=SUPPORT, text=u"the baldio is residual territory")
        response = self.branch(parent=parent.pk, premise_type=SEMANTIC,
                               text=u"undefined, transitional",
                               anchor={"start": 1, "end": 1})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(json.loads(response.content)["anchor"]["text"],
                         u"baldio")

    def test_parent_must_belong_to_the_contention(self):
        other = Contention.objects.create(title=u"Another argument",
                                          user=self.author, language="en")
        foreign = Premise.objects.create(argument=other, user=self.author,
                                         premise_type=SUPPORT, text=u"x")
        response = self.branch(parent=foreign.pk, premise_type=SUPPORT,
                               text=u"y")
        self.assertEqual(response.status_code, 400)

    def test_refuses_unknown_type_and_empty_or_long_text(self):
        self.assertEqual(self.branch(premise_type=42, text=u"x").status_code, 400)
        self.assertEqual(self.branch(premise_type=SUPPORT, text=u"  ").status_code, 400)
        self.assertEqual(self.branch(premise_type=SUPPORT,
                                     text=u"x" * 301).status_code, 400)

    def test_sources_and_related_claim(self):
        other = Contention.objects.create(title=u"Land as pedagogy",
                                          user=self.author, language="en")
        response = self.branch(premise_type=SUPPORT, text=u"see the reading list",
                               sources=u"Undercommons, 2013",
                               related_argument=other.pk)
        self.assertEqual(response.status_code, 201)
        premise = Premise.objects.get(pk=json.loads(response.content)["id"])
        self.assertEqual(premise.sources, u"Undercommons, 2013")
        self.assertEqual(premise.related_argument, other)
        self.assertEqual(self.branch(premise_type=SUPPORT, text=u"x",
                                     related_argument=999999).status_code, 400)

    def test_anchor_is_found_by_its_words_in_markdown_text(self):
        parent = Premise.objects.create(
            argument=self.contention, user=self.author, premise_type=SUPPORT,
            text=u"the [baldio](http://example.org) is *residual* territory")
        # the page counts words of the rendered text: "residual" is word 3
        response = self.branch(parent=parent.pk, premise_type=SEMANTIC,
                               text=u"left over", anchor={
                                   "start": 3, "end": 3, "text": u"residual"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(json.loads(response.content)["anchor"],
                         {"start": 3, "end": 3, "text": u"*residual*"})
        response = self.branch(parent=parent.pk, premise_type=SEMANTIC,
                               text=u"x", anchor={
                                   "start": 1, "end": 1, "text": u"nowhere"})
        self.assertEqual(response.status_code, 400)

    def test_live_json_lists_reasons_and_recordings(self):
        recording = [[0, 0, 0, u"a"]]
        self.branch(premise_type=SUPPORT, text=u"a", tbt=recording)
        url = reverse("contention_live_json", args=[self.contention.slug])
        data = json.loads(self.client.get(url, HTTP_HOST=self.host).content)
        self.assertNotIn("tbt", data["premises"][0])
        data = json.loads(self.client.get(url, {"tbt": 1},
                                          HTTP_HOST=self.host).content)
        self.assertEqual(data["premises"][0]["tbt"], recording)

    def test_live_json_lists_branches_flat(self):
        main = json.loads(self.branch(premise_type=SUPPORT, text=u"a").content)
        self.branch(parent=main["id"], premise_type=OPPOSITION, text=u"b")
        response = self.client.get(
            reverse("contention_live_json", args=[self.contention.slug]),
            HTTP_HOST=self.host)
        data = json.loads(response.content)
        self.assertEqual(data["contention"]["title"], self.contention.title)
        self.assertEqual([(p["text"], p["parent"], p["class"])
                          for p in data["premises"]],
                         [(u"a", None, "because"),
                          (u"b", main["id"], "opposition")])

    def test_opposition_weakens_and_continuation_strengthens(self):
        main = Premise.objects.create(argument=self.contention,
                                      user=self.author,
                                      premise_type=SUPPORT, text=u"a")
        Premise.objects.create(argument=self.contention, user=self.author,
                               parent=main, premise_type=OPPOSITION, text=u"b")
        self.assertEqual(main.update_weight(), 0)
        Premise.objects.create(argument=self.contention, user=self.author,
                               parent=main, premise_type=CONTINUATION,
                               text=u"c")
        self.assertEqual(main.update_weight(), 1)


class CorrectionTest(TestCase):
    """The author corrects the text of a reason from the live map."""
    host = "en.localhost:8000"

    def setUp(self):
        self.author = Profile.objects.create(username="author")
        self.author.set_password("secret")
        self.author.save()
        self.other = Profile.objects.create(username="other")
        self.other.set_password("secret")
        self.other.save()
        self.contention = Contention.objects.create(
            title=u"Climate justice begins with land as pedagogy",
            user=self.author, language="en", is_published=True)
        self.premise = Premise.objects.create(
            argument=self.contention, user=self.author, premise_type=SUPPORT,
            text=u"the baldio is residaul territory",
            tbt=json.dumps([[0, 0, 0, u"the baldio is residaul territory"]]))
        self.client.login(username="author", password="secret")

    def correct(self, premise=None, **data):
        premise = premise or self.premise
        return self.client.post(
            reverse("premise_text", args=[self.contention.slug, premise.pk]),
            json.dumps(data), content_type="application/json",
            HTTP_HOST=self.host)

    def question(self, start, end, text):
        return Premise.objects.create(
            argument=self.contention, user=self.other, parent=self.premise,
            premise_type=SEMANTIC, text=u"?", anchor_start=start,
            anchor_end=end, anchor_text=text)

    def test_the_map_offers_edit_to_the_author_only(self):
        url = reverse("contention_detail", args=[self.contention.slug])
        response = self.client.get(url, {"partial": "tree"},
                                   HTTP_HOST="klap.example.org")
        self.assertContains(
            response, 'data-text="the baldio is residaul territory"')
        self.client.login(username="other", password="secret")
        response = self.client.get(url, {"partial": "tree"},
                                   HTTP_HOST="klap.example.org")
        self.assertNotContains(response, "edit-premise")

    def test_staff_can_edit_and_remove_any_reason_on_the_map(self):
        self.other.is_staff = True
        self.other.save()
        self.client.login(username="other", password="secret")
        response = self.client.get(
            reverse("contention_detail", args=[self.contention.slug]),
            {"partial": "tree"}, HTTP_HOST="klap.example.org")
        self.assertContains(response, "edit-premise")
        self.assertContains(response, "delete_premise")
        self.client.post(reverse("delete_premise", args=[
            self.contention.slug, self.premise.pk]), HTTP_HOST=self.host)
        self.assertFalse(Premise.objects.filter(pk=self.premise.pk).exists())

    def test_profile_of_someone_who_answered_with_new_types(self):
        Premise.objects.create(
            argument=self.contention, user=self.other, parent=self.premise,
            premise_type=CONTINUATION, text=u"so we walk")
        response = self.client.get(
            reverse("auth_profile", args=[self.other.username]),
            HTTP_HOST=self.host)
        self.assertEqual(response.status_code, 200)

    def test_author_corrects_a_typo(self):
        response = self.correct(text=u"the baldio is residual territory ")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["text"],
                         u"the baldio is residual territory")
        premise = Premise.objects.get(pk=self.premise.pk)
        self.assertEqual(premise.text, u"the baldio is residual territory")
        self.assertEqual(replay_tbt(json.loads(premise.tbt)), premise.text)

    def test_the_recording_of_the_correction_is_kept(self):
        correction = [[300, 19, 2, u""], [80, 19, 0, u"ua"]]
        self.correct(text=u"the baldio is residual territory",
                     tbt=correction)
        recording = json.loads(Premise.objects.get(pk=self.premise.pk).tbt)
        self.assertEqual(recording[1:], correction)

    def test_a_wrong_recording_becomes_one_edit(self):
        self.correct(text=u"the baldio is residual territory",
                     tbt=[[0, 0, 0, u"something else"]])
        recording = json.loads(Premise.objects.get(pk=self.premise.pk).tbt)
        self.assertEqual(recording[1], [1000, 19, 2, u"ua"])

    def test_a_reason_without_recording_keeps_none(self):
        Premise.objects.filter(pk=self.premise.pk).update(tbt=None)
        self.correct(text=u"the baldio is residual territory")
        self.assertIsNone(Premise.objects.get(pk=self.premise.pk).tbt)

    def test_only_the_author_can_correct(self):
        self.client.login(username="other", password="secret")
        self.assertEqual(self.correct(text=u"x").status_code, 404)
        self.assertEqual(Premise.objects.get(pk=self.premise.pk).text,
                         u"the baldio is residaul territory")

    def test_staff_can_correct(self):
        self.other.is_staff = True
        self.other.save()
        self.client.login(username="other", password="secret")
        self.assertEqual(self.correct(text=u"x").status_code, 200)

    def test_refuses_empty_or_long_text(self):
        self.assertEqual(self.correct(text=u"  ").status_code, 400)
        self.assertEqual(self.correct(text=u"x" * 301).status_code, 400)
        self.assertEqual(self.correct().status_code, 400)

    def test_questions_keep_their_words(self):
        on_typo = self.question(3, 3, u"residaul")
        after = self.question(4, 4, u"territory")
        before = self.question(1, 1, u"baldio")
        self.correct(text=u"the baldio is the residual common territory")
        self.assertEqual(
            Premise.objects.get(pk=before.pk).anchor(),
            {"start": 1, "end": 1, "text": u"baldio"})
        self.assertEqual(
            Premise.objects.get(pk=on_typo.pk).anchor(),
            {"start": 3, "end": 5, "text": u"the residual common"})
        self.assertEqual(
            Premise.objects.get(pk=after.pk).anchor(),
            {"start": 6, "end": 6, "text": u"territory"})

    def test_a_question_on_removed_words_stays(self):
        on_typo = self.question(3, 3, u"residaul")
        self.correct(text=u"the baldio is territory")
        self.assertEqual(Premise.objects.get(pk=on_typo.pk).anchor(),
                         {"start": 3, "end": 3, "text": u"residaul"})

    def test_claim_correction_moves_the_questions_on_its_words(self):
        question = Premise.objects.create(
            argument=self.contention, user=self.other, premise_type=SEMANTIC,
            text=u"?", anchor_start=6, anchor_end=6, anchor_text=u"pedagogy")
        save_nouns = Contention.save_nouns
        Contention.save_nouns = lambda contention: None  # needs NLTK data
        try:
            self.client.post(
                reverse("contention_edit", args=[self.contention.slug]),
                {"title": u"Climate justice starts with the land as pedagogy",
                 "owner": u"", "sources": u""}, HTTP_HOST=self.host)
        finally:
            Contention.save_nouns = save_nouns
        self.assertEqual(Premise.objects.get(pk=question.pk).anchor(),
                         {"start": 7, "end": 7, "text": u"pedagogy"})


class SitePagesTest(TestCase):
    host = "en.localhost:8000"

    def test_login_page_opens(self):
        response = self.client.get("/login/", HTTP_HOST=self.host)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="password"')

    def test_admin_and_login_without_slash(self):
        for page in ("admin", "login"):
            response = self.client.get("/" + page, HTTP_HOST=self.host)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response["Location"].endswith("/%s/" % page))

    def test_staff_logs_in(self):
        staff = Profile.objects.create(username="organizer", is_staff=True)
        staff.set_password("secret")
        staff.save()
        response = self.client.post(
            "/login/?next=/admin/",
            {"username": "organizer", "password": "secret"},
            HTTP_HOST=self.host)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("/admin/"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), staff.pk)

    def test_page_not_found_is_in_english(self):
        response = self.client.get("/no/such/page", HTTP_HOST=self.host)
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "We did not find this page.",
                            status_code=404)


@override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
class SpanishTest(TestCase):
    """One address for all languages; the selector (es | en) chooses."""
    host = "klap.example.org"

    def setUp(self):
        self.author = Profile.objects.create(username="author")
        self.english = Contention.objects.create(
            title=u"Climate justice begins with land", user=self.author,
            language="en", is_published=True)
        self.spanish = Contention.objects.create(
            title=u"La justicia climática empieza con la tierra",
            user=self.author, language="es", is_published=True)

    def get(self, url, **extra):
        return self.client.get(url, HTTP_HOST=self.host, **extra)

    def test_english_by_default(self):
        response = self.get("/")
        self.assertContains(response, '<html lang="en">')
        self.assertContains(response, "new claim")

    def test_the_browser_language_chooses_spanish(self):
        response = self.get("/", HTTP_ACCEPT_LANGUAGE="es-CO,es;q=0.9,en;q=0.5")
        self.assertContains(response, '<html lang="es">')
        self.assertContains(response, u"nueva afirmación")

    def test_the_selector_keeps_the_choice(self):
        response = self.get("/language/es", data={"next": "/about"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("/about"))
        self.assertEqual(response.cookies["django_language"].value, "es")
        self.assertContains(self.get("/about"), u"Qué es KLAP")
        self.get("/language/en")
        self.assertContains(self.get("/about"), "What KLAP is")

    def test_the_selector_goes_only_to_this_site(self):
        response = self.get("/language/es",
                            data={"next": "https://example.com/"})
        self.assertTrue(response["Location"].endswith(self.host + "/"))
        self.assertEqual(self.get("/language/xx").status_code, 404)

    def test_each_language_lists_its_claims(self):
        english = self.get("/")
        self.assertContains(english, self.english.title)
        self.assertNotContains(english, self.spanish.title)
        self.get("/language/es")
        spanish = self.get("/")
        self.assertContains(spanish, self.spanish.title)
        self.assertNotContains(spanish, self.english.title)

    def test_a_claim_speaks_its_language(self):
        response = self.get(self.spanish.get_absolute_url())
        self.assertContains(response, "jsi18n/?language=es")
        config = json.loads(response.context["live_config"])
        labels = [i["label"] for i in config["instruments"]]
        self.assertIn(u"porque", labels)
        self.assertIn(u"qué queremos decir con", labels)
        self.get("/language/es")
        response = self.get(self.english.get_absolute_url())
        self.assertContains(response, "jsi18n/?language=en")

    def test_the_live_map_texts_in_spanish(self):
        response = self.get("/jsi18n/", data={"language": "es"})
        self.assertContains(response, '"add reason": "agregar raz\\u00f3n"')
        self.assertContains(response, '"stop": "parar"')

    def test_a_new_claim_gets_the_language_of_the_selector(self):
        self.get("/language/es")
        save_nouns = Contention.save_nouns
        Contention.save_nouns = lambda contention: None  # needs NLTK data
        try:
            response = self.client.post(
                reverse("new_argument"),
                {"title": u"Necesitamos más bicicletas", "owner": u"",
                 "sources": u""}, HTTP_HOST=self.host)
        finally:
            Contention.save_nouns = save_nouns
        self.assertEqual(response.status_code, 302)
        claim = Contention.objects.get(title=u"Necesitamos más bicicletas")
        self.assertEqual(claim.language, "es")

    def test_live_map_errors_in_the_language_of_the_claim(self):
        response = self.client.post(
            reverse("contention_branch", args=[self.spanish.slug]),
            json.dumps({"premise_type": SUPPORT, "text": u" "}),
            content_type="application/json", HTTP_HOST=self.host)
        self.assertEqual(json.loads(response.content)["error"],
                         u"escribe un texto")


@override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
class ItalianAndGermanTest(TestCase):
    host = "klap.example.org"

    def setUp(self):
        self.author = Profile.objects.create(username="author")

    def get(self, url, **extra):
        return self.client.get(url, HTTP_HOST=self.host, **extra)

    def check_language(self, code, new_claim, about):
        response = self.get("/", HTTP_ACCEPT_LANGUAGE=code)
        self.assertContains(response, '<html lang="%s">' % code)
        self.assertContains(response, new_claim)
        self.client.cookies.clear()
        self.get("/language/%s" % code)
        self.assertContains(self.get("/about"), about)

    def test_italian(self):
        self.check_language("it", u"nuova affermazione", u"cos'è KLAP")

    def test_german(self):
        self.check_language("de", u"neue Behauptung", u"Was KLAP ist")

    def test_a_claim_speaks_its_language(self):
        for code, label in (("it", u"perché"), ("de", u"weil")):
            claim = Contention.objects.create(
                title=u"claim %s" % code, user=self.author, language=code,
                is_published=True)
            response = self.get(claim.get_absolute_url())
            config = json.loads(response.context["live_config"])
            self.assertIn(label, [i["label"] for i in config["instruments"]])

    def test_each_language_lists_its_claims(self):
        Contention.objects.create(title=u"Il clima cambia", user=self.author,
                                  language="it", is_published=True)
        self.get("/language/it")
        self.assertContains(self.get("/"), u"Il clima cambia")
        self.get("/language/de")
        self.assertNotContains(self.get("/"), u"Il clima cambia")

    def test_the_selector_offers_all_languages(self):
        response = self.get("/")
        for code in ("es", "en", "it", "de"):
            self.assertContains(response, "/language/%s?" % code)

    def test_the_footer_credit_in_each_language(self):
        for code, words in (("en", u"Supported through"),
                            ("es", u"Con el apoyo de"),
                            ("it", u"Con il sostegno di"),
                            ("de", u"Unterstützt durch")):
            self.get("/language/%s" % code)
            response = self.get("/")
            self.assertContains(response, words)
            self.assertContains(response, "https://juliesbicycle.org/")


@override_settings(PREVENT_LANGUAGE_REDIRECTION=True)
class ReasonsTest(TestCase):
    """Reasons as data: order, versions, proposals, comments, signals."""
    host = "klap.example.org"

    def setUp(self):
        from premises import reasons
        self.reasons = reasons
        self.owner = Profile.objects.create(username="owner")
        self.ana = Profile.objects.create(username="ana", first_name="Ana")
        self.ben = Profile.objects.create(username="ben", first_name="Ben")
        for user in (self.owner, self.ana, self.ben):
            user.set_password("secret")
            user.save()
        self.contention = Contention.objects.create(
            title=u"Rivers are persons", user=self.owner, language="en",
            is_published=True)

    def login(self, user):
        self.client.logout()
        self.client.login(username=user.username, password="secret")

    def act(self, action, pk=None, **data):
        args = [self.contention.slug, action] + ([pk] if pk else [])
        name = "reason_action_on" if pk else "reason_action"
        response = self.client.post(reverse(name, args=args), json.dumps(data),
                                    content_type="application/json",
                                    HTTP_HOST=self.host)
        return response.status_code, json.loads(response.content)

    def outline(self, **params):
        response = self.client.get(
            reverse("contention_outline", args=[self.contention.slug]),
            params, HTTP_HOST=self.host)
        return json.loads(response.content)

    def create(self, user, text, **data):
        data.setdefault("premise_type", SUPPORT)
        data["text"] = text
        return self.reasons.create_reason(self.contention, user, data)

    def test_new_reasons_go_last_after_or_first(self):
        a = self.create(self.ana, u"a")
        b = self.create(self.ana, u"b")
        c = self.create(self.ana, u"c", after=a.pk)
        d = self.create(self.ana, u"d", first=True)
        texts = [r["text"] for r in self.outline()["reasons"]]
        self.assertEqual(texts, [u"d", u"a", u"c", u"b"])
        self.assertTrue(a.position < c.position < b.position)

    def test_many_inserts_between_two_renumber(self):
        a = self.create(self.ana, u"a")
        self.create(self.ana, u"z")
        for n in range(60):
            self.create(self.ana, u"x%d" % n, after=a.pk)
        texts = [r["text"] for r in self.outline()["reasons"]]
        self.assertEqual(texts[0], u"a")
        self.assertEqual(texts[-1], u"z")
        self.assertEqual(texts[1], u"x59")

    def test_outline_is_depth_first_with_depth(self):
        a = self.create(self.ana, u"a")
        self.create(self.ben, u"a1", parent=a.pk, premise_type=OBJECTION)
        self.create(self.ana, u"b")
        reasons = self.outline()["reasons"]
        self.assertEqual([(r["text"], r["depth"]) for r in reasons],
                         [(u"a", 0), (u"a1", 1), (u"b", 0)])
        self.assertEqual(reasons[1]["class"], "but")

    def test_author_changes_directly_and_old_versions_are_refused(self):
        a = self.create(self.ana, u"rivers carry life")
        self.login(self.ana)
        status, data = self.act("change", a.pk, text=u"rivers carry all life",
                                version=0)
        self.assertEqual((status, data["done"]), (200, "applied"))
        self.assertEqual(Premise.objects.get(pk=a.pk).version, 1)
        status, data = self.act("change", a.pk, text=u"x", version=0)
        self.assertEqual(status, 409)
        kinds = list(Premise.objects.get(pk=a.pk).revisions
                     .values_list("kind", flat=True))
        self.assertEqual(kinds, ["edited", "created"])

    def test_someone_else_makes_a_proposal_the_author_takes_it(self):
        a = self.create(self.ana, u"rivers carry life")
        self.login(self.ben)
        status, data = self.act("change", a.pk, text=u"rivers carry soil",
                                version=0)
        self.assertEqual(data["done"], "proposed")
        self.assertEqual(Premise.objects.get(pk=a.pk).text,
                         u"rivers carry life")
        proposal = data["proposal"]["id"]
        # ben cannot decide; ana can
        self.assertEqual(self.act("decide", proposal, accept=True)[0], 403)
        self.login(self.ana)
        status, data = self.act("decide", proposal, accept=True)
        self.assertEqual(status, 200)
        self.assertEqual(Premise.objects.get(pk=a.pk).text,
                         u"rivers carry soil")
        self.assertEqual(self.act("decide", proposal, accept=True)[0], 409)

    def test_quiet_time_takes_space_proposals_unless_someone_objects(self):
        from datetime import timedelta
        from django.utils import timezone
        from premises.models import Proposal
        a = self.create(self.ana, u"one")
        b = self.create(self.ana, u"two")
        c = self.create(self.ana, u"three")
        p1 = self.reasons.edit_reason(a, self.ben, {"text": u"ONE",
                                                    "version": 0},
                                      auto=True)[1]
        p2 = self.reasons.edit_reason(b, self.ben, {"text": u"TWO",
                                                    "version": 0},
                                      auto=True)[1]
        p3 = self.reasons.edit_reason(c, self.ben, {"text": u"THREE",
                                                    "version": 0})[1]
        self.reasons.object_to(p2, self.owner)
        Proposal.objects.update(due_at=timezone.now() - timedelta(minutes=1))
        self.reasons.settle_proposals(self.contention)
        self.assertEqual(Premise.objects.get(pk=a.pk).text, u"ONE")
        self.assertEqual(Premise.objects.get(pk=b.pk).text, u"two")
        self.assertEqual(Premise.objects.get(pk=c.pk).text, u"three")
        self.assertEqual(Proposal.objects.get(pk=p3.pk).status, "pending")

    def test_a_proposal_on_an_older_text_is_never_taken_by_itself(self):
        from datetime import timedelta
        from django.utils import timezone
        from premises.models import Proposal
        a = self.create(self.ana, u"one")
        self.reasons.edit_reason(a, self.ben, {"text": u"ONE", "version": 0},
                                 auto=True)
        self.reasons.edit_reason(a, self.ana, {"text": u"one!", "version": 0})
        Proposal.objects.update(due_at=timezone.now() - timedelta(minutes=1))
        self.reasons.settle_proposals(self.contention)
        self.assertEqual(Premise.objects.get(pk=a.pk).text, u"one!")

    def test_owner_of_the_claim_keeps_it(self):
        a = self.create(self.ana, u"one")
        self.login(self.owner)
        status, data = self.act("change", a.pk, text=u"one.", version=0)
        self.assertEqual(data["done"], "applied")

    def test_a_reason_with_answers_is_not_removed(self):
        a = self.create(self.ana, u"one")
        self.create(self.ben, u"under", parent=a.pk)
        self.login(self.ana)
        status, data = self.act("remove", a.pk, version=0)
        self.assertEqual(status, 400)
        self.assertTrue(Premise.objects.get(pk=a.pk).is_approved)

    def test_remove_and_bring_back_from_history(self):
        a = self.create(self.ana, u"one")
        self.login(self.ana)
        self.assertEqual(self.act("remove", a.pk, version=0)[1]["removed"],
                         a.pk)
        self.assertEqual(self.outline()["reasons"], [])
        history = json.loads(self.client.get(
            reverse("reason_action_on", args=[self.contention.slug,
                                              "history", a.pk]),
            HTTP_HOST=self.host).content)["history"]
        created = [row for row in history if row["kind"] == "created"][0]
        status, data = self.act("restore", a.pk, revision=created["id"])
        self.assertEqual(status, 200)
        self.assertEqual([r["text"] for r in self.outline()["reasons"]],
                         [u"one"])

    def test_comments_and_signals(self):
        a = self.create(self.ana, u"one")
        self.login(self.ben)
        self.act("comment", a.pk, text=u"why?", anonymous=True)
        self.act("signal", a.pk, kind="unsure")
        self.login(self.owner)
        self.act("signal", a.pk, kind="agree")
        self.act("signal", a.pk, kind="object")  # changes, not adds
        reason = self.outline()["reasons"][0]
        self.assertEqual(reason["signals"],
                         {"agree": 0, "unsure": 1, "object": 1,
                          "mine": "object"})
        self.assertEqual(reason["comments"][0]["author"]["name"], u"Ben")
        self.login(self.ana)  # not a keeper: "someone"
        comment = self.outline()["reasons"][0]["comments"][0]
        self.assertEqual(comment["author"]["name"], u"someone")
        self.assertIsNone(comment["author"]["id"])
        # the signals do not touch the supporters or the weight
        self.assertEqual(Premise.objects.get(pk=a.pk).supporters.count(), 0)
        # only the writer or a keeper removes a comment
        self.login(self.ana)
        self.assertEqual(self.act("uncomment", comment["id"])[0], 403)
        self.login(self.owner)
        self.assertEqual(self.act("uncomment", comment["id"])[0], 200)

    def test_anonymous_reason_shows_someone_except_to_its_author(self):
        self.login(self.ana)
        response = self.client.post(
            reverse("contention_branch", args=[self.contention.slug]),
            json.dumps({"premise_type": SUPPORT, "text": u"hidden",
                        "anonymous": True}),
            content_type="application/json", HTTP_HOST=self.host)
        self.assertEqual(json.loads(response.content)["author"]["id"],
                         self.ana.pk)
        self.assertTrue(Premise.objects.get(text=u"hidden").is_anonymous)
        self.login(self.ben)
        reason = self.outline()["reasons"][0]
        self.assertEqual(reason["author"]["name"], u"someone")
        live = json.loads(self.client.get(
            reverse("contention_live_json", args=[self.contention.slug]),
            HTTP_HOST=self.host).content)
        self.assertNotIn(u"Ana", json.dumps(live["premises"]))
        tree = self.client.get(
            reverse("contention_detail", args=[self.contention.slug]),
            {"partial": "tree"}, HTTP_HOST=self.host).content
        self.assertNotIn("/ana", tree)
        profile = self.client.get(reverse("auth_profile", args=["ana"]),
                                  HTTP_HOST=self.host).content
        self.assertNotIn("hidden", profile)
        self.login(self.owner)  # a keeper sees the name
        self.assertEqual(self.outline()["reasons"][0]["author"]["name"],
                         u"Ana")

    def test_revision_answers_same(self):
        self.create(self.ana, u"one")
        revision = self.outline()["claim"]["revision"]
        self.assertTrue(self.outline(rev=revision)["same"])
        self.create(self.ana, u"two")
        self.assertNotIn("same", self.outline(rev=revision))
