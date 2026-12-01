# -*- coding: utf-8 -*-
"""
The actions on reasons as JSON, for the claim map (premises/urls.py) and
for the notes of a space (spaces/views.py): one place that reads the body,
calls premises/reasons.py and says what happened.

    result = act(request, contention, "change", pk=12,
                 keeper_of=lambda premise: False,
                 auto_of=lambda premise: False)
    -> (status, payload, premise or None)
"""
import json

from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import ugettext as _

from premises.models import Comment, Premise, PremiseRevision, Proposal
from premises.outline import proposal_data, reason_data
from premises import reasons
from premises.reasons import ReasonError

ACTIONS = ("create", "change", "remove", "comment", "uncomment", "signal",
           "decide", "withdraw", "object", "history", "restore")


def body(request):
    try:
        data = json.loads(request.body or "{}")
    except ValueError:
        raise ReasonError("invalid JSON")
    if not isinstance(data, dict):
        raise ReasonError("invalid JSON")
    return data


def get_ip_address(request):
    return (request.META.get("HTTP_X_FORWARDED_FOR") or
            request.META.get("REMOTE_ADDR"))


def reason_of(contention, pk):
    return get_object_or_404(Premise, argument=contention, pk=pk)


def fresh(premise, viewer, keeper):
    """The reason as the editor shows it, after a change."""
    keeper = keeper or reasons.is_keeper(premise.argument, viewer)
    premise = (Premise.objects.select_related("user", "related_argument")
               .prefetch_related("comments__user", "signals")
               .get(pk=premise.pk))
    proposals = list(Proposal.objects.filter(premise=premise,
                                             status="pending")
                     .select_related("by").prefetch_related("objectors"))
    return reason_data(premise, 0, viewer, keeper, proposals,
                       premise.revisions.count(),
                       premise.published_children().exists())


def act(request, contention, action, pk=None, keeper_of=None, auto_of=None):
    """
    Runs one action. Returns (status, payload, premise): premise is the
    reason that was touched (for the caller to note it), or None.
    """
    keeper_of = keeper_of or (lambda premise: False)
    auto_of = auto_of or (lambda premise: False)
    user = request.user
    try:
        data = body(request) if request.method == "POST" else {}
        if action == "create":
            premise = reasons.create_reason(contention, user, data,
                                            get_ip_address(request))
            return 201, {"reason": fresh(premise, user, keeper_of(premise)),
                         "revision": revision(contention)}, premise

        if action == "uncomment":
            comment = get_object_or_404(Comment, premise__argument=contention,
                                        pk=pk)
            reasons.remove_comment(comment, user, keeper_of(comment.premise))
            return 200, {"removed": True,
                         "revision": revision(contention)}, comment.premise

        if action in ("decide", "withdraw", "object"):
            proposal = get_object_or_404(Proposal, premise__argument=contention,
                                         pk=pk)
            premise = proposal.premise
            keeper = keeper_of(premise)
            if action == "decide":
                proposal = reasons.decide(proposal, user,
                                          bool(data.get("accept")), keeper)
            elif action == "withdraw":
                reasons.withdraw(proposal, user)
            else:
                reasons.object_to(proposal, user, data.get("on", True) is not False)
            premise = Premise.objects.get(pk=premise.pk)
            payload = {"revision": revision(contention)}
            if premise.is_approved:
                payload["reason"] = fresh(premise, user, keeper)
            else:
                payload["removed"] = premise.pk
            return 200, payload, premise

        premise = reason_of(contention, pk)
        keeper = keeper_of(premise)
        if action == "history":
            return 200, {"history": history(premise, user, keeper)}, None
        if not premise.is_approved and action != "restore":
            raise ReasonError(_("This reason was removed."), 404)

        if action == "change":
            done, result = reasons.edit_reason(premise, user, data, keeper,
                                               auto_of(premise))
            payload = {"done": done, "revision": revision(contention)}
            payload["reason"] = fresh(premise, user, keeper)
            if done == "proposed":
                payload["proposal"] = proposal_data(result, premise, user,
                                                    keeper)
            return 200, payload, premise
        if action == "remove":
            done, result = reasons.remove_reason(premise, user, data, keeper,
                                                 auto_of(premise))
            payload = {"done": done, "revision": revision(contention)}
            if done == "applied":
                payload["removed"] = premise.pk
            else:
                payload["reason"] = fresh(premise, user, keeper)
            return 200, payload, premise
        if action == "comment":
            reasons.add_comment(premise, user, data.get("text"),
                                data.get("anonymous"))
            return 201, {"reason": fresh(premise, user, keeper),
                         "revision": revision(contention)}, premise
        if action == "signal":
            kind = data.get("kind")
            reasons.set_signal(premise, user, kind if kind else None)
            return 200, {"reason": fresh(premise, user, keeper),
                         "revision": revision(contention)}, premise
        if action == "restore":
            found = get_object_or_404(PremiseRevision, premise=premise,
                                      pk=data.get("revision"))
            premise = reasons.restore_revision(premise, found, user, keeper)
            return 200, {"reason": fresh(premise, user, keeper),
                         "revision": revision(contention)}, premise
        raise ReasonError("unknown action", 404)
    except ReasonError as error:
        return error.status, {"error": error.message}, None
    except Http404:
        return 404, {"error": _("This reason is not part of this claim.")}, None


def revision(contention):
    return type(contention).objects.filter(pk=contention.pk).values_list(
        "revision", flat=True)[0]


def history(premise, viewer, keeper):
    keeper = keeper or reasons.is_keeper(premise.argument, viewer)
    rows = []
    for item in premise.revisions.select_related("by")[:100]:
        if item.by is None:
            author = {"id": None, "name": u"", "anonymous": False}
        else:
            holder = type("Holder", (object,), {})()
            holder.user, holder.is_anonymous = item.by, item.by_anonymous
            author = reasons.author_for(holder, viewer, keeper)
        rows.append({"id": item.pk, "version": item.version,
                     "kind": item.kind, "text": item.text,
                     "type": item.premise_type,
                     "sources": item.sources, "author": author,
                     "date": item.created.isoformat()})
    return rows
