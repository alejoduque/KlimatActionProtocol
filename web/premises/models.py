# -*- coding: utf-8 -*-
from collections import defaultdict
from django.utils import timezone
from datetime import datetime
from math import log
from operator import itemgetter
from uuid import uuid4
from markdown2 import markdown
from unidecode import unidecode

from django.utils.html import escape
from django.core import validators
from django.conf import settings
from django.template.loader import render_to_string
from django.db import models
from django.db.models import Count, Q
from django.template.defaultfilters import slugify
from django.utils.encoding import smart_unicode
from django.utils.functional import curry
from django.utils.translation import ugettext_lazy as _, get_language
from django.utils.html import strip_tags
from i18n.utils import normalize_language_code

from newsfeed.constants import (
    NEWS_TYPE_FALLACY, NEWS_TYPE_PREMISE, NEWS_TYPE_CONTENTION)
from premises.constants import MAX_PREMISE_CONTENT_LENGTH
from premises.managers import LanguageManager, DeletePreventionManager
from premises.mixins import DeletePreventionMixin
from premises.utils import replace_with_link
from nouns.models import Noun
from nouns.utils import build_ngrams

OBJECTION = 0
SUPPORT = 1
SITUATION = 2
# instruments added for collective assemblies
CONTINUATION = 3
OPPOSITION = 4
REFORMULATION = 5
SEMANTIC = 6
SPECULATION = 7

epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)

PREMISE_TYPES = (
    (OBJECTION, _("but")),
    (SUPPORT, _("because")),
    (SITUATION, _("however")),
    (CONTINUATION, _("and so")),
    (OPPOSITION, _("on the contrary")),
    (REFORMULATION, _("in other words")),
    (SEMANTIC, _("what do we mean by")),
    (SPECULATION, _("what if")),
)

PREMISE_CLASSES = {
    OBJECTION: "but",
    SUPPORT: "because",
    SITUATION: "however",
    CONTINUATION: "continuation",
    OPPOSITION: "opposition",
    REFORMULATION: "reformulation",
    SEMANTIC: "semantic",
    SPECULATION: "speculation",
}

# one line on each reason type, shown while it is typed (live.js); the same
# as templates/premises/examples/premise_type.html
PREMISE_HELP = {
    OBJECTION: _("a reason against the claim"),
    SUPPORT: _("a reason that supports the claim"),
    SITUATION: _("more information or a condition"),
    CONTINUATION: _("a result of the claim; it takes the claim further"),
    OPPOSITION: _("the opposite claim"),
    REFORMULATION: _("the claim in different words, to make sure that you understand it"),
    SEMANTIC: _("a question about the meaning of one word"),
    SPECULATION: _("a different possibility"),
}

# premises that strengthen or weaken their parent; the rest (however, in
# other words, what do we mean by, what if) open the argument without
# scoring it.
# the gap between the positions of two siblings; a reason placed between
# two others takes the middle (premises/reasons.py renumbers when it is small)
POSITION_STEP = 1024.0

# how a reason written without a name shows its author
ANONYMOUS_USER = {"id": None, "username": "", "name": "", "anonymous": True}

SUPPORTING_TYPES = (SUPPORT, CONTINUATION)
OPPOSING_TYPES = (OBJECTION, OPPOSITION)

FALLACY_TYPES = (
    ("BeggingTheQuestion,", _("Begging The Question")),
    ("IrrelevantConclusion", _("Irrelevant Conclusion")),
    ("FallacyOfIrrelevantPurpose", _("Fallacy Of Irrelevant Purpose")),
    ("FallacyOfRedHerring", _("Fallacy Of Red Herring")),
    ("ArgumentAgainstTheMan", _("Argument Against TheMan")),
    ("PoisoningTheWell", _("Poisoning The Well")),
    ("FallacyOfTheBeard", _("Fallacy Of The Beard")),
    ("FallacyOfSlipperySlope", _("Fallacy Of Slippery Slope")),
    ("FallacyOfFalseCause", _("Fallacy Of False Cause")),
    ("FallacyOfPreviousThis", _("Fallacy Of Previous This")),
    ("JointEffect", _("Joint Effect")),
    ("WrongDirection", _("Wrong Direction")),
    ("FalseAnalogy", _("False Analogy")),
    ("SlothfulInduction", _("Slothful Induction")),
    ("AppealToBelief", _("Appeal To Belief")),
    ("PragmaticFallacy", _("Pragmatic Fallacy")),
    ("FallacyOfIsToOught", _("Fallacy Of Is To Ought")),
    ("ArgumentFromForce", _("Argument From Force")),
    ("ArgumentToPity", _("Argument To Pity")),
    ("PrejudicialLanguage", _("Prejudicial Language")),
    ("FallacyOfSpecialPleading", _("Fallacy Of Special Pleading")),
    ("AppealToAuthority", _("Appeal To Authority"))
)


class Contention(DeletePreventionMixin, models.Model):
    title = models.CharField(
        max_length=255, verbose_name=_("Argument"),
        help_text=render_to_string("premises/examples/contention.html"))
    slug = models.SlugField(max_length=255, blank=True)
    description = models.TextField(
        null=True, blank=True, verbose_name=_("Description"), )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="arguments")
    owner = models.CharField(
        max_length=255, null=True, blank=True,
        verbose_name=_("Original Discourse"),
        help_text=render_to_string("premises/examples/owner.html"))
    sources = models.TextField(
        null=True, blank=True,
        verbose_name=_("Sources"),
        help_text=render_to_string("premises/examples/sources.html"))
    is_featured = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    is_public = models.BooleanField(default=True)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_modification = models.DateTimeField(auto_now_add=True)
    ip_address = models.CharField(max_length=255, null=True, blank=True)
    language = models.CharField(max_length=5, null=True,
                                choices=[(language, language) for language in
                                         settings.AVAILABLE_LANGUAGES])
    nouns = models.ManyToManyField('nouns.Noun', blank=True, null=True,
                                   related_name="contentions")
    related_nouns = models.ManyToManyField('nouns.Noun', blank=True, null=True,
                                           related_name="contentions_related")

    score = models.FloatField(blank=True, null=True)
    # goes up by one with every change of the reasons (premises/reasons.py):
    # a page that has revision N asks only "anything after N?"
    revision = models.IntegerField(default=0)
    objects = LanguageManager()

    class Meta:
        ordering = ["-date_creation"]

    def __unicode__(self):
        return smart_unicode(self.title)

    def get_premises(self):
        return (
            self.premises
                .filter(is_approved=True)
                .select_related('user', 'related_argument')
                .prefetch_related('supporters', 'reports')
                .annotate(
                    report_count=Count('reports', distinct=True),
                    supporter_count=Count('supporters', distinct=True))
                .order_by('-weight')
        )

    def serialize(self, authenticated_user=None):
        premises = self.get_premises()
        main_premises = [
            premise.serialize(premises, authenticated_user)
            for premise in premises
            if (premise.parent_id is None)
        ]

        return {
            'id': self.id,
            'user': self.user.serialize(),
            'title': self.title,
            'description': self.description,
            'owner': self.owner,
            'sources': self.sources,
            'is_published': self.is_published,
            'slug': self.slug,
            'absolute_url': self.get_absolute_url(),
            'language': self.language,
            'full_url': self.get_full_url(),
            'premises': main_premises,
            'date_creation': self.date_creation,
            'overview': self.overview(main_premises)
        }

    def partial_serialize(self, parent_id, authenticated_user=None):
        premises = self.get_premises()

        parent = list(premise.serialize(premises, authenticated_user) for premise in premises
                      if premise.parent_id == parent_id)

        return {
            'id': self.id,
            'slug': self.slug,
            'absolute_url': self.get_absolute_url(),
            'language': self.language,
            'full_url': self.get_full_url(),
            'premises': parent,
            'date_creation': self.date_creation
        }

    def overview(self, premises=None, show_percent=True):

        if premises is None:
            premises = self.published_children().values('weight', 'premise_type')

        supported = sum(premise['weight'] + 1 for premise in premises
                        if premise['premise_type'] in SUPPORTING_TYPES
                        if premise['weight'] >= 0)

        objected = sum(premise['weight'] + 1 for premise in premises
                       if premise['premise_type'] in OPPOSING_TYPES
                       if premise['weight'] >= 0)

        total = supported + objected

        if supported > objected:
            status = 'supported'
        elif supported < objected:
            status = 'objected'
        else:
            status = 'neutral'

        if total > 0 and show_percent:
            return {
                'support': 100 * float(supported) / total,
                'objection': 100 * float(objected) / total,
                'status': status
            }

        return {
            'support': supported,
            'objection': objected,
            'status': status
        }

    @models.permalink
    def get_absolute_url(self):
        return 'contention_detail', [self.slug]

    def epoch_seconds(self, date):
        """Returns the number of seconds from the epoch to date."""
        td = date - epoch
        return td.days * 86400 + td.seconds + (float(td.microseconds) / 1000000)

    def calculate_score(self):
        """The hot formula. Should match the equivalent function in postgres."""
        s = self.premises.exclude(user__id=self.user.id).count()
        if s < 1:
            return 0
        order = log(max(abs(s), 1), 10)
        sign = 1 if s > 0 else -1 if s < 0 else 0
        seconds = self.epoch_seconds(self.date_creation) - 1134028003
        return round(sign * order + seconds / 45000, 7)

    def get_full_url(self):
        scheme = "https" if getattr(settings, 'PREVENT_LANGUAGE_REDIRECTION', False) else "http"
        if getattr(settings, 'PREVENT_LANGUAGE_REDIRECTION', False):
            return "%s://%s%s" % (scheme, settings.BASE_DOMAIN, self.get_absolute_url())
        return "http://%(language)s.%(domain)s%(path)s" % {
            "language": self.language,
            "domain": settings.BASE_DOMAIN,
            "path": self.get_absolute_url()
        }

    def save(self, *args, **kwargs):
        """
        - Make unique slug if it is not given.
        """
        if not self.slug:
            slug = slugify(unidecode(self.title))
            duplications = Contention.objects.filter(slug=slug)
            if duplications.exists():
                self.slug = "%s-%s" % (slug, uuid4().hex)
            else:
                self.slug = slug

        if not kwargs.pop('skip_date_update', False):
            self.date_modification = datetime.now()

        if self.pk and not kwargs.get('update_fields') and \
                Contention.objects.filter(pk=self.pk).exists():
            # revision only goes up in the database (premises/reasons.py
            # bump); a copy of the claim read before never sets it back
            kwargs['update_fields'] = [
                field.name for field in self._meta.concrete_fields
                if field.name not in ('id', 'revision')]
        return super(Contention, self).save(*args, **kwargs)

    def published_premises(self, parent=None, ignore_parent=False):
        premises = self.premises.filter(is_approved=True)
        if ignore_parent:
            return premises
        return premises.filter(parent=parent)

    published_children = published_premises

    def children_by_premise_type(self, premise_type=None, ignore_parent=False):
        return (self.published_premises(ignore_parent=ignore_parent)
                .filter(premise_type=premise_type))

    because = curry(children_by_premise_type,
                    premise_type=SUPPORT, ignore_parent=True)
    but = curry(children_by_premise_type,
                premise_type=OBJECTION, ignore_parent=True)
    however = curry(children_by_premise_type,
                    premise_type=SITUATION, ignore_parent=True)

    def update_sibling_counts(self):
        for premise in self.premises.filter():
            premise.update_sibling_counts()

    def last_user(self):
        try:
            # add date_creation
            premise = self.premises.filter(is_anonymous=False).order_by("-pk")[0]
        except IndexError:
            user = self.user
        else:
            user = premise.user
        return user

    def last_premise(self):
        return self.published_premises(ignore_parent=True).latest("pk")

    def width(self):
        return self.published_children(ignore_parent=True).count()

    def get_actor(self):
        """
        Encapsulated for newsfeed app.
        """
        return self.user

    def get_newsfeed_type(self):
        return NEWS_TYPE_CONTENTION

    def get_newsfeed_bundle(self):
        return {
            "id": self.id,
            "language": self.language,
            "title": self.title,
            "owner": self.owner,
            "uri": self.get_absolute_url()
        }

    def get_overview_bundle(self):
        return {
            "id": self.id,
            "title": self.title,
            "sender": self.user.serialize(show_email=False),
            "date_creation": self.date_creation,
            "date_modification": self.date_modification,
            "premise_count": self.premises.count(),
            "absolute_url": self.get_full_url(),
            "support_rate": self.overview(show_percent=True)['support']
        }

    def contributors(self):
        from profiles.models import Profile
        # avoid circular import

        return Profile.objects.filter(
            id__in=self.premises.filter(is_anonymous=False)
            .values_list("user_id", flat=True)
        )

    def extract_nouns(self):
        ngrams = set(build_ngrams(self.title,
                                  language=self.language))

        nouns = (
            Noun
            .objects
            .prefetch_related('keywords')
            .filter(
                Q(is_active=True),
                Q(language=self.language),
                Q(text__in=ngrams) |
                Q(keywords__text__in=ngrams,
                  keywords__is_active=True)
            )
        )

        return nouns

    def save_nouns(self):
        nouns = self.extract_nouns()
        for noun in nouns:
            self.nouns.add(noun)

    def formatted_title(self, tag='a'):
        language = normalize_language_code(get_language())
        title = strip_tags(self.title)
        select = {'length': 'Length(nouns_noun.text)'}
        nouns = (self
                 .nouns
                 .extra(select=select)
                 .filter(language=language)
                 .prefetch_related('keywords')
                 .order_by('-length'))

        for noun in nouns:
            keywords = (
                noun.active_keywords().values_list(
                    'text', flat=True
                )
            )
            sorted_keywords = sorted(
                keywords,
                key=len,
                reverse=True
            )

            for keyword in sorted_keywords:
                replaced = replace_with_link(
                    title,
                    keyword,
                    noun.get_absolute_url(),
                    tag
                )

                if replaced is not None:
                    title = replaced
                    continue

            replaced = replace_with_link(
                title,
                noun.text,
                noun.get_absolute_url(),
                tag
            )

            if replaced is not None:
                title = replaced

        return title

    highlighted_title = curry(formatted_title, tag='span')

    def related_contentions(self):
        if self.related_nouns.exists():
            source = self.related_nouns
        else:
            source = self.nouns

        nouns = source.prefetch_related('out_relations')
        noun_ids = set(nouns.values_list('pk', flat=True))

        for noun in nouns.all():
            relations = set(noun.out_relations.values_list('target', flat=True))
            noun_ids = noun_ids.union(relations)

        available_nouns = (
            Noun.objects.filter(
                language=normalize_language_code(get_language()),
                id__in=noun_ids
            ).annotate(
                contention_count=Count('contentions'),
            ).filter(
                contentions__is_published=True
            ).prefetch_related(
                'contentions'
            )
        )

        serialized = [{
            'noun': noun,
            'contentions': (
                noun
                .contentions
                .exclude(pk=self.pk)
                .values('title', 'slug')
                .order_by('?')  # find a proper way to randomize
                                # suggestions
                [:7]
            )
        } for noun in available_nouns]

        return filter(itemgetter('contentions'), serialized)

    def update_premise_weights(self):
        for child in self.published_children():
            child.update_weight()

    def channel(self):
        from nouns.models import Channel

        if self.related_nouns.exists():
            nouns = self.related_nouns.all()
        else:
            nouns = self.nouns.all()

        if not nouns:
            return

        channel = Channel.objects.filter(
            nouns__in=nouns,
            language=normalize_language_code(get_language())
        ).first()

        return channel


class Premise(DeletePreventionMixin, models.Model):
    argument = models.ForeignKey(Contention, related_name="premises")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='user_premises')
    parent = models.ForeignKey("self", related_name="children",
                               null=True, blank=True,
                               verbose_name=_("Parent"),
                               help_text=_("The parent of premise. If you don't choose " +
                                           "anything, it will be a main premise."))
    premise_type = models.IntegerField(
        default=SUPPORT,
        choices=PREMISE_TYPES, verbose_name=_("Premise Type"),
        help_text=render_to_string("premises/examples/premise_type.html"))
    text = models.TextField(
        null=True, blank=True,
        verbose_name=_("Premise Content"),
        help_text=render_to_string("premises/examples/premise.html"),
        validators=[validators.MaxLengthValidator(MAX_PREMISE_CONTENT_LENGTH)])
    sources = models.TextField(
        null=True, blank=True, verbose_name=_("Sources"),
        help_text=render_to_string("premises/examples/premise_source.html"))
    related_argument = models.ForeignKey(Contention, related_name="related_premises",
                                         blank=True, null=True,
                                         verbose_name=_('Related Argument'),
                                         help_text=_("You can also associate your premise "
                                                     "with an argument."))
    is_approved = models.BooleanField(default=True, verbose_name=_("Published"))
    collapsed = models.BooleanField(default=False)
    supporters = models.ManyToManyField(settings.AUTH_USER_MODEL,
                                        related_name="supporting")
    sibling_count = models.IntegerField(default=1)  # denormalized field
    child_count = models.IntegerField(default=1)  # denormalized field
    max_sibling_count = models.IntegerField(default=1)  # denormalized field
    date_creation = models.DateTimeField(auto_now_add=True)
    ip_address = models.CharField(max_length=255, null=True, blank=True)
    weight = models.IntegerField(default=0)
    # word span of the parent text (or of the contention title for main
    # premises) this premise speaks to, as indexes into text.split()
    anchor_start = models.PositiveIntegerField(null=True, blank=True)
    anchor_end = models.PositiveIntegerField(null=True, blank=True)
    anchor_text = models.CharField(max_length=255, null=True, blank=True)
    # Time Based Text recording of how the premise was typed:
    # JSON list of [delay_ms, position, delete_count, inserted_text]
    tbt = models.TextField(null=True, blank=True)
    # the place among its siblings, in the notes of a space (the claim map
    # orders by weight); set on the first save, after the last sibling
    position = models.FloatField(null=True, blank=True)
    # goes up by one with every change: an edit made on an older version
    # is refused (premises/reasons.py)
    version = models.IntegerField(default=0)
    # written without a name: the page says "someone"; who wrote it is
    # kept for that person, the keepers and the staff (to stop abuse)
    is_anonymous = models.BooleanField(default=False)

    objects = DeletePreventionManager()

    def __unicode__(self):
        return smart_unicode(self.text)

    def public_user(self):
        """The author, or None when the reason was written without a name."""
        return None if self.is_anonymous else self.user

    def is_collapsed(self):
        return self.report_count > 3

    def serialize(self, premise_lookup, authenticated_user=None):

        if authenticated_user is not None:
            supported = self.supporters.filter(
                id=authenticated_user.id
            ).exists()
        else:
            supported = False

        children = [
            premise.serialize(premise_lookup, authenticated_user)
            for premise in premise_lookup
            if premise.parent_id == self.id
        ]

        related_argument = None

        if self.related_argument:
            related_argument = {
                'title': self.related_argument.title,
                'absolute_url': self.related_argument.get_absolute_url()
            }

        bundle = {
            'id': self.id,
            'children': children,
            'supported_by_authenticated_user': supported,
            'supporter_count': self.supporter_count,
            'user': ANONYMOUS_USER if self.is_anonymous else self.user.serialize(),
            'is_anonymous': self.is_anonymous,
            'mine': (authenticated_user is not None and
                     authenticated_user.id == self.user_id),
            'premise_type': self.premise_type,
            'premise_type_label': self.get_premise_type_display(),
            'premise_class': self.premise_class(),
            'text': self.text,
            'formatted_text': self.formatted_text,
            'sources': self.sources,
            'is_approved': self.is_approved,
            'is_collapsed': self.is_collapsed(),
            'max_sibling_count': self.max_sibling_count,
            'child_count': self.child_count,
            'date_creation': self.date_creation,
            'fallacies': self.fallacies(authenticated_user),
            'fallacy_count': self.report_count,
            'weight': self.weight,
            'related_argument': related_argument,
            'anchor': self.anchor(),
            'has_tbt': bool(self.tbt),
            'version': self.version,
        }
        from premises.outline import extras  # comments, signals, proposals
        bundle.update(extras(self, authenticated_user))
        return bundle

    def anchor(self):
        if self.anchor_start is None:
            return None
        return {
            'start': self.anchor_start,
            'end': self.anchor_end,
            'text': self.anchor_text,
        }

    def anchor_source_text(self):
        """The text the anchor's word indexes point into."""
        if self.parent_id:
            return self.parent.text or ''
        return self.argument.title

    @models.permalink
    def get_absolute_url(self):
        return 'premise_detail', [self.argument.slug, self.pk]

    def get_list_url(self):
        return '%s?view=list' % self.get_absolute_url()

    @property
    def parent_users(self):
        current = self
        parent_users_ = []
        while current.parent:
            if current.parent.user != self.user:
                parent_users_.append(current.parent.user)
            current = current.parent
        return list(set(parent_users_))

    def update_sibling_counts(self):
        count = self.get_siblings().count()
        self.get_siblings().update(sibling_count=count)

    def get_siblings(self):
        return Premise.objects.filter(parent=self.parent,
                                      argument=self.argument)

    def published_children(self):
        return self.children.filter(is_approved=True)

    def sub_tree_ids(self, current=None, children_ids=None):
        # RETURNS ALL THE CHILD PREMISE IDS
        current = self if current is None else current
        children_ids = children_ids if children_ids != None else []
        for child in current.children.all():
            children_ids.append(child.id)
            self.sub_tree_ids(current=child, children_ids=children_ids)
        return children_ids

    def premise_class(self):
        return PREMISE_CLASSES.get(self.premise_type)

    def reported_by(self, user):
        return self.reports.filter(reporter=user).exists()

    def formatted_sources(self):
        return markdown(escape(self.sources), safe_mode=True)

    def formatted_text(self):
        return markdown(escape(self.text), safe_mode=True)

    def width(self):
        return self.published_children().count()

    def fallacies(self, authenticated_user=None):
        reports = self.reports.values('fallacy_type', 'reporter_id',
                                      'reporter__username', 'reason')
        fallacies = set(report['fallacy_type'] for report in reports)
        mapping = dict(FALLACY_TYPES)

        user_reports = set()
        reasons = defaultdict(list)
    
        for report in reports:
            if (authenticated_user is not None and 
                    report['reporter_id'] == authenticated_user.id):
                user_reports.add(report['fallacy_type'])

            if report['reason'] is not None:
                reasons[report['fallacy_type']].append({
                    'reporter': report['reporter__username'],
                    'reason': report['reason']
                })

        return [{
            'type': fallacy,
            'label': mapping.get(fallacy),
            'reasons': reasons.get(fallacy),
            'reported_by_authenticated_user': fallacy in user_reports
        } for fallacy in fallacies if fallacy]

    def get_actor(self):
        # Encapsulated for newsfeed app.
        return None if self.is_anonymous else self.user

    def get_newsfeed_type(self):
        return NEWS_TYPE_PREMISE

    def get_newsfeed_bundle(self):
        related_argument = None

        if self.related_argument:
            related_argument = self.related_argument.get_newsfeed_bundle()

        return {
            "id": self.id,
            "language": self.argument.language,
            "premise_type": self.premise_type,
            "premise_class": self.premise_class(),
            "text": self.text,
            "sources": self.sources,
            "contention": self.argument.get_newsfeed_bundle(),
            'related_argument': related_argument
        }

    def get_parent(self):
        return self.parent or self.argument

    def recent_supporters(self):
        return self.supporters.values("id", "username")[0:5]

    def children_by_premise_type(self, premise_type=None):
        return self.published_children().filter(premise_type=premise_type)

    def save_karma_tree(self):
        for user in self.parent_users:
            karma = user.calculate_karma()
            user.karma = karma
            user.save()

    def save(self, *args, **kwargs):
        # self.save_karma_tree()
        if self.position is None and self.argument_id:
            last = (Premise.objects.filter(argument_id=self.argument_id,
                                           parent_id=self.parent_id)
                    .exclude(pk=self.pk)
                    .aggregate(models.Max("position"))["position__max"])
            self.position = (last or 0) + POSITION_STEP
        return super(Premise, self).save(*args, **kwargs)

    because = curry(children_by_premise_type, premise_type=SUPPORT)
    but = curry(children_by_premise_type, premise_type=OBJECTION)
    however = curry(children_by_premise_type, premise_type=SITUATION)

    def update_weight(self):
        weight = 1 + self.supporters.count() - self.reports.count()

        for child in self.published_children():
            child_weight = child.update_weight()

            if child.premise_type in OPPOSING_TYPES:
                weight -= child_weight

            if child.premise_type in SUPPORTING_TYPES:
                weight += child_weight

        self.weight = weight
        self.save()

        return weight


class Report(models.Model):
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL,
                                 related_name='reports')
    premise = models.ForeignKey(Premise,
                                related_name='reports',
                                blank=True,
                                null=True)
    contention = models.ForeignKey(Contention,
                                   related_name='reports',
                                   blank=True,
                                   null=True)
    reason = models.TextField(verbose_name=_("Reason"), null=True, blank=False,
                              help_text=_('Please explain that why the premise is a fallacy.'))
    fallacy_type = models.CharField(
        _("Fallacy Type"), choices=FALLACY_TYPES, null=True, blank=False,
        max_length=255, default="Wrong Direction",
        help_text=render_to_string("premises/examples/fallacy.html"))

    def __unicode__(self):
        return smart_unicode(self.fallacy_type)

    def save_karma(self):
        karma = self.premise.user.calculate_karma()
        self.premise.user.karma = karma
        self.premise.user.save()

    def save(self, *args, **kwargs):
        self.save_karma()
        return super(Report, self).save(*args, **kwargs)

    def get_actor(self):
        """
        Encapsulated for newsfeed app.
        """
        return self.reporter

    def get_newsfeed_type(self):
        return NEWS_TYPE_FALLACY

    def get_newsfeed_bundle(self):
        return {
            "language": self.contention.language,
            "reason": self.reason,
            "fallacy_type": self.fallacy_type,
            "premise": self.premise.get_newsfeed_bundle(),
            "contention": self.contention.get_newsfeed_bundle()
        }


# ------------------------------------------------- history, proposals, voices

REVISION_KINDS = (
    ("created", "created"), ("edited", "edited"), ("moved", "moved"),
    ("typed", "typed"), ("accepted", "accepted"), ("removed", "removed"),
    ("restored", "restored"),
)


class PremiseRevision(models.Model):
    """What a reason was after each change; only added to."""
    premise = models.ForeignKey(Premise, related_name="revisions")
    version = models.IntegerField()
    kind = models.CharField(max_length=12, choices=REVISION_KINDS)
    text = models.TextField(blank=True, default="")
    premise_type = models.IntegerField()
    parent = models.ForeignKey(Premise, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="+")
    position = models.FloatField(null=True, blank=True)
    sources = models.TextField(blank=True, default="")
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                           on_delete=models.SET_NULL, related_name="+")
    by_anonymous = models.BooleanField(default=False)
    proposal = models.ForeignKey("Proposal", null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]


PROPOSAL_PENDING, PROPOSAL_ACCEPTED, PROPOSAL_DECLINED, PROPOSAL_WITHDRAWN = (
    "pending", "accepted", "declined", "withdrawn")
PROPOSAL_STATUSES = [(status, status) for status in (
    PROPOSAL_PENDING, PROPOSAL_ACCEPTED, PROPOSAL_DECLINED,
    PROPOSAL_WITHDRAWN)]
PROPOSAL_KINDS = [(kind, kind) for kind in ("edit", "move", "remove")]


class Proposal(models.Model):
    """
    A change of a reason by someone who is not its author: it waits for the
    author or a keeper; a proposal with auto=True is taken after a quiet
    time without objection (premises/reasons.py settle_proposals).
    """
    premise = models.ForeignKey(Premise, related_name="proposals")
    base_version = models.IntegerField()
    kind = models.CharField(max_length=8, choices=PROPOSAL_KINDS,
                            default="edit")
    text = models.TextField(null=True, blank=True)
    premise_type = models.IntegerField(null=True, blank=True)
    parent = models.ForeignKey(Premise, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="+")
    move_parent = models.BooleanField(default=False)
    sources = models.TextField(null=True, blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="proposals")
    is_anonymous = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=PROPOSAL_STATUSES,
                              default=PROPOSAL_PENDING)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True,
                                   blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    auto = models.BooleanField(default=False)
    due_at = models.DateTimeField(null=True, blank=True)
    objectors = models.ManyToManyField(settings.AUTH_USER_MODEL,
                                       related_name="+", blank=True)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["id"]


class Comment(DeletePreventionMixin, models.Model):
    """A short comment on a reason. It does not count in the weight."""
    premise = models.ForeignKey(Premise, related_name="comments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL,
                             related_name="premise_comments")
    text = models.TextField()
    is_anonymous = models.BooleanField(default=False)
    created = models.DateTimeField(default=timezone.now)

    objects = DeletePreventionManager()

    class Meta:
        ordering = ["id"]


SIGNAL_AGREE, SIGNAL_UNSURE, SIGNAL_OBJECT = 0, 1, 2
SIGNAL_KINDS = ((SIGNAL_AGREE, "agree"), (SIGNAL_UNSURE, "unsure"),
                (SIGNAL_OBJECT, "object"))
SIGNAL_NAMES = dict(SIGNAL_KINDS)


class PremiseSignal(models.Model):
    """
    "I agree", "I am not sure", "I object", once per person and reason.
    Only the counts leave the server; they do not change the weight.
    """
    premise = models.ForeignKey(Premise, related_name="signals")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+")
    kind = models.IntegerField(choices=SIGNAL_KINDS)
    updated = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = (("premise", "user"),)
