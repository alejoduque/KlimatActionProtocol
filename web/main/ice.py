# -*- coding: utf-8 -*-
"""
ICE servers for the WebRTC mesh (static/js/assembly/room.js).

With TURN_SECRET set, KLAP gives each page time-limited credentials for its
own coturn ("TURN REST API", coturn's use-auth-secret): the username is
"<expiry>:<user id>" and the password is base64(HMAC-SHA1(secret, username)).
coturn checks them with the same secret, so no password is stored anywhere
and a leaked credential stops working after TURN_TTL seconds.

Without TURN_SECRET, settings.ICE_SERVERS is used as it is.
"""
import base64
import hashlib
import hmac
import time

from django.conf import settings


def turn_credentials(secret, user_id, ttl, now=None):
    expiry = int(now if now is not None else time.time()) + int(ttl)
    username = "%d:%s" % (expiry, user_id)
    digest = hmac.new(secret.encode("utf-8"), username.encode("utf-8"),
                      hashlib.sha1).digest()
    return username, base64.b64encode(digest).decode("ascii")


def ice_servers(user=None):
    secret = getattr(settings, "TURN_SECRET", None)
    host = getattr(settings, "TURN_HOST", None)
    if not (secret and host):
        return getattr(settings, "ICE_SERVERS", [])
    user_id = getattr(user, "pk", None) or "guest"
    username, credential = turn_credentials(
        secret, user_id, getattr(settings, "TURN_TTL", 24 * 3600))
    turn = ["turn:%s:3478?transport=udp" % host,
            "turn:%s:3478?transport=tcp" % host]
    if getattr(settings, "TURN_TLS", True):
        turn.append("turns:%s:5349?transport=tcp" % host)
    return [
        {"urls": ["stun:%s:3478" % host]},
        {"urls": turn, "username": username, "credential": credential},
    ]
