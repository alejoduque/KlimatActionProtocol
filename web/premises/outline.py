# -*- coding: utf-8 -*-
"""
A claim and all its reasons, in the order of the notes (each reason, then
its answers, by position): for the editor of a space, for the claim map and
for the exports. Who wrote what goes through reasons.author_for, so a reason
written without a name shows "someone".
"""
from collections import defaultdict

from django.db.models import Count

from premises.models import (
    PREMISE_CLASSES, PREMISE_TYPES, PROPOSAL_PENDING, Premise,
    PremiseRevision, Proposal, SIGNAL_NAMES)
from premises.reasons import author_for, is_keeper, may_edit

LABELS = dict(PREMISE_TYPES)


def label(premise_type):
    value = LABELS.get(premise_type)
    return unicode(value) if value is not None else u""


def claim_data(contention, viewer=None, keeper=False):
    return {
        "id": contention.pk,
        "slug": contention.slug,
        "title": contention.title,
        "description": contention.description or u"",
        "owner": contention.owner or u"",
        "sources": contention.sources or u"",
        "url": contention.get_absolute_url(),
        "author": {"id": contention.user_id,
                   "name": contention.user.first_name or
                   u"guest-%s" % contention.user.username[:4]},
        "revision": contention.revision,
        "published": contention.is_published,
        "mayEdit": is_keeper(contention, viewer, keeper),
    }


def outline(contention, viewer=None, keeper_of=None):
    """
    {"claim": {...}, "reasons": [...]}: the reasons depth first, each with
    its depth. keeper_of(premise) -> True when the viewer keeps the place
    where that reason was written (a space).
    """
    keeper_of = keeper_of or (lambda premise: False)
    premises = list(
        Premise.objects.filter(argument=contention, is_approved=True)
        .select_related("user", "related_argument")
        .prefetch_related("comments__user", "signals")
        .order_by("position", "date_creation", "id"))
    by_id = dict((premise.pk, premise) for premise in premises)
    children = defaultdict(list)
    for premise in premises:
        parent = premise.parent_id if premise.parent_id in by_id else None
        children[parent].append(premise)

    proposals = defaultdict(list)
    for proposal in (Proposal.objects
                     .filter(premise__argument=contention,
                             status=PROPOSAL_PENDING)
                     .select_related("by")
                     .prefetch_related("objectors")):
        proposals[proposal.premise_id].append(proposal)

    revisions = dict(
        (row["premise"], row["count"]) for row in
        PremiseRevision.objects.filter(premise__argument=contention)
        .values("premise").annotate(count=Count("id")))

    reasons = []
    claim_keeper = is_keeper(contention, viewer)

    def walk(parent, depth):
        for premise in children.get(parent, []):
            reasons.append(reason_data(premise, depth, viewer,
                                       claim_keeper or keeper_of(premise),
                                       proposals.get(premise.pk, []),
                                       revisions.get(premise.pk, 0),
                                       bool(children.get(premise.pk))))
            walk(premise.pk, depth + 1)
    walk(None, 0)
    return {"claim": claim_data(contention, viewer), "reasons": reasons}


def reason_data(premise, depth, viewer, keeper, proposals, revisions,
                has_children):
    signals = dict((name, 0) for name in SIGNAL_NAMES.values())
    mine_signal = None
    for signal in premise.signals.all():
        signals[SIGNAL_NAMES[signal.kind]] += 1
        if viewer is not None and signal.user_id == viewer.id:
            mine_signal = SIGNAL_NAMES[signal.kind]
    signals["mine"] = mine_signal
    related = None
    if premise.related_argument_id:
        related = {"title": premise.related_argument.title,
                   "url": premise.related_argument.get_absolute_url()}
    viewer_id = viewer.id if viewer is not None else None
    return {
        "id": premise.pk,
        "parent": premise.parent_id,
        "depth": depth,
        "type": premise.premise_type,
        "class": PREMISE_CLASSES.get(premise.premise_type),
        "label": label(premise.premise_type),
        "text": premise.text or u"",
        "sources": premise.sources or u"",
        "anchor": premise.anchor(),
        "related": related,
        "author": author_for(premise, viewer, keeper),
        "mine": viewer_id is not None and viewer_id == premise.user_id,
        "mayEdit": may_edit(premise, viewer, keeper),
        "version": premise.version,
        "position": premise.position,
        "date": premise.date_creation.isoformat(),
        "weight": premise.weight,
        "hasChildren": has_children,
        "revisions": revisions,
        "signals": signals,
        "comments": [{
            "id": comment.pk,
            "text": comment.text,
            "author": author_for(comment, viewer, keeper),
            "mine": viewer_id is not None and viewer_id == comment.user_id,
            "date": comment.created.isoformat(),
        } for comment in premise.comments.all()],
        "proposals": [proposal_data(proposal, premise, viewer, keeper)
                      for proposal in proposals],
    }


def proposal_data(proposal, premise, viewer, keeper):
    viewer_id = viewer.id if viewer is not None else None
    objectors = [user.pk for user in proposal.objectors.all()]
    return {
        "id": proposal.pk,
        "kind": proposal.kind,
        "text": proposal.text,
        "type": proposal.premise_type,
        "class": PREMISE_CLASSES.get(proposal.premise_type)
        if proposal.premise_type is not None else None,
        "label": label(proposal.premise_type)
        if proposal.premise_type is not None else None,
        "parent": proposal.parent_id if proposal.move_parent else None,
        "moves": proposal.move_parent,
        "sources": proposal.sources,
        "author": author_for(proposal, viewer, keeper),
        "mine": viewer_id is not None and viewer_id == proposal.by_id,
        "date": proposal.created.isoformat(),
        "due": proposal.due_at.isoformat() if proposal.due_at else None,
        "objections": len(objectors),
        "objected": viewer_id in objectors,
        "stale": proposal.base_version != premise.version,
        "mayDecide": may_edit(premise, viewer, keeper),
    }


def extras(premise, viewer=None):
    """Comments, signals and proposals of one reason, for the claim map."""
    keeper = is_keeper(premise.argument, viewer)
    proposals = list(Proposal.objects.filter(premise=premise,
                                             status=PROPOSAL_PENDING)
                     .select_related("by").prefetch_related("objectors"))
    data = reason_data(premise, 0, viewer, keeper, proposals, 0, False)
    return {"comments": data["comments"], "signals": data["signals"],
            "proposals": data["proposals"], "may_edit": data["mayEdit"]}
