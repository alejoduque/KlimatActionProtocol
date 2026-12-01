# -*- coding: utf-8 -*-
"""
Reasons of a claim: how they are made, changed, moved and removed, from the
claim map or from the notes of a space, with their history.

- The author (or a keeper) changes a reason directly. Anyone else makes a
  proposal; the author or a keeper takes or declines it. A proposal made in
  a space (auto=True) is taken after PROPOSAL_QUIET_HOURS when nobody
  objected and the reason did not change meanwhile.
- Every change gets a PremiseRevision, and Contention.revision goes up by
  one, so a page asks only "anything after N?".
- Keepers: the staff, the owner of the claim, and whoever the caller says
  (the keepers of the space where the reason was written).

The premises app never imports spaces: the views of spaces call these
functions and add what spaces need.
"""
import json
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone
from django.utils.translation import ugettext as _

from premises.constants import MAX_PREMISE_CONTENT_LENGTH
from premises.models import (
    Comment, Contention, Premise, PremiseRevision, PremiseSignal, Proposal,
    POSITION_STEP, PREMISE_TYPES, PROPOSAL_ACCEPTED, PROPOSAL_DECLINED,
    PROPOSAL_PENDING, PROPOSAL_WITHDRAWN, SEMANTIC, SIGNAL_KINDS,
    SIGNAL_NAMES)

MAX_COMMENT = 1000
MAX_SOURCES = 2000
MAX_TBT_ENTRIES = 5000


class ReasonError(Exception):
    def __init__(self, message, status=400):
        super(ReasonError, self).__init__(message)
        self.message = message
        self.status = status


def quiet_hours():
    return getattr(settings, "PROPOSAL_QUIET_HOURS", 24)


# ------------------------------------------------------------ who may do what

def is_keeper(contention, user, keeper=False):
    """keeper: True when the caller knows the user keeps the place where the
    reason was written (a space)."""
    if keeper:
        return True
    if user is None or not user.is_authenticated():
        return False
    return bool(user.is_staff or user.is_superuser or
                contention.user_id == user.id)


def may_edit(premise, user, keeper=False):
    return (user is not None and user.id == premise.user_id) or \
        is_keeper(premise.argument, user, keeper)


def author_for(obj, viewer=None, keeper=False):
    """
    {id, name, anonymous} of the author of a reason, comment or proposal.
    Written without a name: "someone", except for that person, a keeper or
    the staff (they see the name, marked as hidden for others).
    """
    user = getattr(obj, "user", None) or getattr(obj, "by", None)
    anonymous = getattr(obj, "is_anonymous", False)
    name = user.first_name or u"guest-%s" % user.username[:4] if user else u""
    if not anonymous:
        return {"id": user.id if user else None, "name": name,
                "anonymous": False}
    sees = viewer is not None and user is not None and (
        viewer.id == user.id or keeper or viewer.is_staff or
        viewer.is_superuser)
    return {"id": user.id if sees else None,
            "name": name if sees else _("someone"),
            "anonymous": True}


# ------------------------------------------------------------------ history

def bump(contention):
    Contention.objects.filter(pk=contention.pk).update(
        revision=F("revision") + 1, date_modification=timezone.now())


def snapshot(premise, kind, by=None, anonymous=False, proposal=None):
    return PremiseRevision.objects.create(
        premise=premise, version=premise.version, kind=kind,
        text=premise.text or u"", premise_type=premise.premise_type,
        parent_id=premise.parent_id, position=premise.position,
        sources=premise.sources or u"", by=by, by_anonymous=anonymous,
        proposal=proposal)


def first_revision(premise):
    """The state before the first change, written when it is needed."""
    if not premise.revisions.exists():
        snapshot(premise, "created", premise.user, premise.is_anonymous)


# ----------------------------------------------------------------- positions

def siblings(contention, parent_id, exclude=None):
    found = (Premise.objects.filter(argument=contention, parent_id=parent_id,
                                    is_approved=True)
             .order_by("position", "date_creation", "id"))
    if exclude is not None:
        found = found.exclude(pk=exclude)
    return list(found)


def renumber(items):
    for index, item in enumerate(items):
        item.position = (index + 1) * POSITION_STEP
        Premise.objects.filter(pk=item.pk).update(position=item.position)


def place(contention, parent_id, after=None, first=False, exclude=None):
    """
    The position for a reason under parent_id: right after the sibling
    `after`, first, or (default) last.
    """
    items = siblings(contention, parent_id, exclude)
    if not items:
        return POSITION_STEP
    if first:
        return items[0].position - POSITION_STEP
    if after is None:
        return items[-1].position + POSITION_STEP
    ids = [item.pk for item in items]
    if after not in ids:
        return items[-1].position + POSITION_STEP
    index = ids.index(after)
    if index == len(items) - 1:
        return items[-1].position + POSITION_STEP
    low, high = items[index].position, items[index + 1].position
    if high - low < 1e-6:
        renumber(items)
        low, high = items[index].position, items[index + 1].position
    return (low + high) / 2.0


# ------------------------------------------------------------------ checking

def clean_text(text, required=True):
    if not isinstance(text, basestring):
        raise ReasonError(_("text is required"))
    text = text.strip()
    if required and not text:
        raise ReasonError(_("text is required"))
    if len(text) > MAX_PREMISE_CONTENT_LENGTH:
        raise ReasonError(_("text is too long"))
    return text


def clean_type(value):
    if value not in dict(PREMISE_TYPES):
        raise ReasonError("unknown premise type")
    return value


def clean_parent(contention, value, moving=None):
    """The parent of a reason (None: the claim); never inside itself."""
    if value is None:
        return None
    try:
        parent = contention.published_premises(
            ignore_parent=True).get(pk=value)
    except (Premise.DoesNotExist, ValueError, TypeError):
        raise ReasonError("unknown parent")
    if moving is not None:
        current = parent
        while current is not None:
            if current.pk == moving.pk:
                raise ReasonError(_("A reason cannot go under itself."))
            current = current.parent
    return parent


def clean_sources(value):
    if value is None:
        return None
    if not isinstance(value, basestring):
        raise ReasonError("invalid sources")
    return value.strip()[:MAX_SOURCES]


def set_anchor(premise, anchor):
    """The word the reason speaks to ("what do we mean by")."""
    from premises.views import find_anchor  # the same rule as the claim map
    if not anchor:
        if premise.premise_type == SEMANTIC:
            raise ReasonError(_("a semantic challenge needs a word"))
        return
    if not isinstance(anchor, dict):
        raise ReasonError("invalid anchor")
    words = premise.anchor_source_text().split()
    start, end = anchor.get("start"), anchor.get("end")
    text = anchor.get("text")
    if not (isinstance(start, int) and isinstance(end, int)):
        start = end = 0  # only the word: it is looked up
    elif not 0 <= start <= end < len(words):
        raise ReasonError(_("anchor is out of range"))
    if isinstance(text, basestring) and text.strip():
        span = find_anchor(words, start, end, text)
        if span is None:
            raise ReasonError(_("the word is not in the text"))
        start, end = span
    elif not words:
        raise ReasonError(_("the word is not in the text"))
    premise.anchor_start = start
    premise.anchor_end = end
    premise.anchor_text = u" ".join(words[start:end + 1])[:255]


# ------------------------------------------------------------------ creating

def create_reason(contention, user, data, ip_address=None):
    """
    A new reason. data: {premise_type, text, parent, anchor, sources,
    related_argument, tbt, anonymous, after (a sibling id), first}.
    """
    from premises.signals import (added_premise_for_contention,
                                  added_premise_for_premise)
    from premises.views import replay_tbt

    premise_type = clean_type(data.get("premise_type"))
    text = clean_text(data.get("text"))
    parent = clean_parent(contention, data.get("parent"))
    premise = Premise(argument=contention, parent=parent,
                      premise_type=premise_type, text=text, user=user,
                      is_approved=True, ip_address=ip_address,
                      is_anonymous=bool(data.get("anonymous")))
    set_anchor(premise, data.get("anchor"))

    recording = data.get("tbt")
    if (isinstance(recording, list) and len(recording) <= MAX_TBT_ENTRIES and
            replay_tbt(recording) is not None and
            replay_tbt(recording).strip() == text):
        premise.tbt = json.dumps(recording, separators=(",", ":"))

    sources = clean_sources(data.get("sources"))
    if sources:
        premise.sources = sources

    related = data.get("related_argument")
    if related is not None:
        try:
            premise.related_argument = Contention.objects.get(pk=related)
        except (Contention.DoesNotExist, ValueError, TypeError):
            raise ReasonError(_("unknown related claim"))

    after = data.get("after")
    premise.position = place(
        contention, parent.pk if parent else None,
        after=after if isinstance(after, int) else None,
        first=bool(data.get("first")))
    premise.save()
    contention.update_sibling_counts()

    if parent:
        added_premise_for_premise.send(sender=None, premise=premise)
    else:
        added_premise_for_contention.send(sender=None, premise=premise)

    contention.date_modification = timezone.now()
    contention.update_premise_weights()
    contention.save()
    bump(contention)
    return Premise.objects.select_related("user").get(pk=premise.pk)


# ------------------------------------------------------------------ changing

def changes_from(premise, data):
    """The changes asked for, checked: {text, premise_type, parent, sources,
    anchor}; only the keys that are given."""
    changes = {}
    if "text" in data:
        changes["text"] = clean_text(
            data["text"], required=not premise.related_argument_id)
    if "premise_type" in data:
        changes["premise_type"] = clean_type(data["premise_type"])
    if "parent" in data:
        parent = clean_parent(premise.argument, data["parent"], moving=premise)
        changes["parent"] = parent.pk if parent else None
    if "sources" in data:
        changes["sources"] = clean_sources(data["sources"]) or u""
    if "anchor" in data:
        changes["anchor"] = data["anchor"]
    return changes


@transaction.atomic
def apply_changes(premise, changes, by, kind="edited", anonymous=False,
                  proposal=None, after=None, first=False):
    """Writes the changes to the reason, with its history."""
    from premises.views import move_anchors

    premise = Premise.objects.select_for_update().get(pk=premise.pk)
    first_revision(premise)
    old_text = premise.text or u""
    weights = False

    if "text" in changes and changes["text"] != old_text:
        premise.text = changes["text"]
    if ("premise_type" in changes and
            changes["premise_type"] != premise.premise_type):
        premise.premise_type = changes["premise_type"]
        weights = True
    if "sources" in changes:
        premise.sources = changes["sources"]
    moved = "parent" in changes and changes["parent"] != premise.parent_id
    if moved:
        premise.parent_id = changes["parent"]
        weights = True
    if moved or after is not None or first:
        premise.position = place(premise.argument, premise.parent_id,
                                 after=after, first=first, exclude=premise.pk)
    if "anchor" in changes or (moved and premise.anchor_start is not None):
        set_anchor(premise, changes.get("anchor") or (
            {"text": premise.anchor_text} if premise.anchor_text else None))
    elif premise.premise_type == SEMANTIC and premise.anchor_start is None:
        raise ReasonError(_("a semantic challenge needs a word"))

    premise.version += 1
    premise.save()
    if premise.text != old_text:
        move_anchors(premise.children.all(), old_text, premise.text or u"")
    snapshot(premise, kind, by, anonymous, proposal)
    contention = premise.argument
    if weights:
        contention.update_sibling_counts()
        contention.update_premise_weights()
    bump(contention)
    return premise


def edit_reason(premise, user, data, keeper=False, auto=False):
    """
    A change of a reason. data has the changes, "version" (the version the
    person saw) and "anonymous". Returns ("applied", premise) for the author
    or a keeper, or ("proposed", proposal) for anyone else. auto: the
    proposal may be taken after the quiet time (it was made in a space).
    """
    version = data.get("version")
    if not isinstance(version, int):
        raise ReasonError("version is required")
    changes = changes_from(premise, data)
    after = data.get("after") if isinstance(data.get("after"), int) else None
    first = bool(data.get("first"))
    if not changes and after is None and not first:
        raise ReasonError(_("Nothing changed."))
    anonymous = bool(data.get("anonymous"))
    kind = "moved" if ("parent" in changes or after or first) and \
        "text" not in changes else "edited"

    if may_edit(premise, user, keeper):
        if version != premise.version:
            raise ReasonError(_("Someone changed this reason meanwhile. "
                                "Look at it again."), 409)
        return "applied", apply_changes(premise, changes, user, kind,
                                        anonymous, after=after, first=first)

    # a proposal; a newer one of the same person takes the place of theirs
    Proposal.objects.filter(premise=premise, by=user,
                            status=PROPOSAL_PENDING).update(
        status=PROPOSAL_WITHDRAWN, decided_at=timezone.now())
    proposal = Proposal.objects.create(
        premise=premise, base_version=version,
        kind="move" if kind == "moved" else "edit",
        text=changes.get("text"),
        premise_type=changes.get("premise_type"),
        parent_id=changes.get("parent"),
        move_parent="parent" in changes,
        sources=changes.get("sources"),
        by=user, is_anonymous=anonymous, auto=auto,
        due_at=timezone.now() + timedelta(hours=quiet_hours()) if auto
        else None)
    notify_author(premise, proposal)
    bump(premise.argument)
    return "proposed", proposal


def remove_reason(premise, user, data, keeper=False, auto=False):
    """
    Removes a reason (it can be brought back from its history by a keeper).
    A reason with reasons under it stays: its branches would be lost.
    """
    if premise.published_children().exists():
        raise ReasonError(_("This reason has answers under it. Remove them "
                            "first, or move them."))
    version = data.get("version")
    if may_edit(premise, user, keeper):
        if isinstance(version, int) and version != premise.version:
            raise ReasonError(_("Someone changed this reason meanwhile. "
                                "Look at it again."), 409)
        first_revision(premise)
        premise.version += 1
        premise.is_approved = False
        premise.save()
        snapshot(premise, "removed", user, bool(data.get("anonymous")))
        contention = premise.argument
        contention.update_sibling_counts()
        contention.update_premise_weights()
        bump(contention)
        return "applied", premise
    Proposal.objects.filter(premise=premise, by=user,
                            status=PROPOSAL_PENDING).update(
        status=PROPOSAL_WITHDRAWN, decided_at=timezone.now())
    proposal = Proposal.objects.create(
        premise=premise, base_version=premise.version, kind="remove",
        by=user, is_anonymous=bool(data.get("anonymous")),
        # removing words of someone else never happens by itself
        auto=False)
    notify_author(premise, proposal)
    bump(premise.argument)
    return "proposed", proposal


def restore_revision(premise, revision, user, keeper=False):
    """An older version of a reason, back as a new change."""
    if not may_edit(premise, user, keeper):
        raise ReasonError(_("Only the author or a keeper can do this."), 403)
    changes = {"text": revision.text, "premise_type": revision.premise_type,
               "sources": revision.sources}
    if not premise.is_approved:
        premise.is_approved = True
        premise.save(update_fields=["is_approved"])
    return apply_changes(premise, changes, user, "restored")


# ---------------------------------------------------------------- proposals

def proposal_changes(proposal):
    if proposal.kind == "remove":
        return None
    changes = {}
    if proposal.text is not None:
        changes["text"] = proposal.text
    if proposal.premise_type is not None:
        changes["premise_type"] = proposal.premise_type
    if proposal.move_parent:
        changes["parent"] = proposal.parent_id
    if proposal.sources is not None:
        changes["sources"] = proposal.sources
    return changes


def decide(proposal, user, accept, keeper=False, auto=False):
    """The author or a keeper takes or declines a proposal."""
    premise = proposal.premise
    if not auto and not may_edit(premise, user, keeper):
        raise ReasonError(_("Only the author or a keeper can decide."), 403)
    status = PROPOSAL_ACCEPTED if accept else PROPOSAL_DECLINED
    with transaction.atomic():
        # only one decision: the first one that changes the status
        taken = Proposal.objects.filter(
            pk=proposal.pk, status=PROPOSAL_PENDING).update(
            status=status, decided_by=None if auto else user,
            decided_at=timezone.now(), auto=proposal.auto)
        if not taken:
            raise ReasonError(_("This proposal was already decided."), 409)
        if accept:
            if proposal.kind == "remove":
                if premise.published_children().exists():
                    raise ReasonError(_("This reason has answers under it. "
                                        "Remove them first, or move them."))
                first_revision(premise)
                premise.version += 1
                premise.is_approved = False
                premise.save()
                snapshot(premise, "removed", proposal.by,
                         proposal.is_anonymous, proposal)
                premise.argument.update_premise_weights()
            else:
                apply_changes(premise, proposal_changes(proposal),
                              proposal.by, "accepted",
                              proposal.is_anonymous, proposal)
    bump(premise.argument)
    return Proposal.objects.get(pk=proposal.pk)


def withdraw(proposal, user):
    if proposal.by_id != user.id:
        raise ReasonError(_("Only who made the proposal can take it back."),
                          403)
    Proposal.objects.filter(pk=proposal.pk, status=PROPOSAL_PENDING).update(
        status=PROPOSAL_WITHDRAWN, decided_at=timezone.now())
    bump(proposal.premise.argument)


def object_to(proposal, user, on=True):
    """"I object": the proposal waits for the author or a keeper."""
    if on:
        proposal.objectors.add(user)
    else:
        proposal.objectors.remove(user)
    bump(proposal.premise.argument)


def settle_proposals(contention):
    """
    Takes the proposals made in a space after their quiet time, when nobody
    objected and the reason did not change meanwhile. Runs when the claim is
    read; there is no clock on the server.
    """
    due = (Proposal.objects
           .filter(premise__argument=contention, status=PROPOSAL_PENDING,
                   auto=True, due_at__lte=timezone.now(),
                   objectors__isnull=True)
           .select_related("premise"))
    for proposal in due:
        if proposal.premise.version != proposal.base_version:
            continue
        try:
            decide(proposal, None, True, auto=True)
        except ReasonError:
            continue


def notify_author(premise, proposal):
    """The author hears of a proposal on their reason (KLAP notifications)."""
    try:
        from profiles.models import (Notification,
                                     NOTIFICATION_PROPOSAL_FOR_PREMISE)
    except ImportError:
        return
    if proposal.by_id == premise.user_id:
        return
    Notification.objects.create(
        sender=None if proposal.is_anonymous else proposal.by,
        recipient=premise.user,
        notification_type=NOTIFICATION_PROPOSAL_FOR_PREMISE,
        target_object_id=premise.id)


# ----------------------------------------------------------------- comments

def add_comment(premise, user, text, anonymous=False):
    if not isinstance(text, basestring) or not text.strip():
        raise ReasonError(_("Write the comment first."))
    text = text.strip()
    if len(text) > MAX_COMMENT:
        raise ReasonError(_("The comment is too long."))
    comment = Comment.objects.create(premise=premise, user=user, text=text,
                                     is_anonymous=bool(anonymous))
    bump(premise.argument)
    return comment


def remove_comment(comment, user, keeper=False):
    if not (user.id == comment.user_id or
            is_keeper(comment.premise.argument, user, keeper)):
        raise ReasonError(_("Only who wrote it or a keeper can remove it."),
                          403)
    comment.delete()
    bump(comment.premise.argument)


# ------------------------------------------------------------------ signals

def set_signal(premise, user, kind):
    """kind: "agree", "unsure", "object", or None to take it back."""
    names = dict((name, value) for value, name in SIGNAL_KINDS)
    if kind is None:
        PremiseSignal.objects.filter(premise=premise, user=user).delete()
    else:
        if kind not in names:
            raise ReasonError("unknown signal")
        updated = PremiseSignal.objects.filter(
            premise=premise, user=user).update(kind=names[kind],
                                               updated=timezone.now())
        if not updated:
            PremiseSignal.objects.create(premise=premise, user=user,
                                         kind=names[kind])
    bump(premise.argument)
    return signal_counts(premise, user)


def signal_counts(premise, user=None):
    counts = dict((name, 0) for name in SIGNAL_NAMES.values())
    for signal in premise.signals.all():
        counts[SIGNAL_NAMES[signal.kind]] += 1
        if user is not None and signal.user_id == user.id:
            counts["mine"] = SIGNAL_NAMES[signal.kind]
    counts.setdefault("mine", None)
    return counts
