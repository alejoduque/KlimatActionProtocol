#!/usr/bin/env bash
#
# Installs coturn, the STUN/TURN relay that lets voice and video pass between
# people on different networks (4G, carrier NAT, office and school wifi).
# Without it, calls in a space or on the claim map often do not connect.
# For Ubuntu (tested on 18.04), on the server of the KLAP checkout.
# Safe to run again: it keeps the secret and rewrites the configuration.
#
#   sudo bash realtime/coturn/install.sh klap.example.org
#
# What it does:
#   1. apt install coturn
#   2. Copies the Let's Encrypt certificate of the host for TURN over TLS,
#      and installs a renewal hook that copies it again
#   3. Writes /etc/turnserver.conf (backup kept): shared secret, no relay to
#      private addresses, quotas, ports 3478 (udp+tcp), 5349 (tls) and
#      RELAY_MIN..RELAY_MAX (udp)
#   4. Opens these ports in ufw, when ufw is active
#   5. Writes TURN_HOST and TURN_SECRET to web/main/settings_local.py and
#      restarts klap.service, so pages get credentials (web/main/ice.py)
#
# coturn changes nothing in nginx, and nothing of the other sites.

set -euo pipefail

HOST="${1:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$(cd "$HERE/../.." && pwd)"
LOCAL="$APP_DIR/web/main/settings_local.py"
CONF="/etc/turnserver.conf"
CERTS="/etc/coturn"
HOOK="/etc/letsencrypt/renewal-hooks/deploy/klap-coturn.sh"
RELAY_MIN="${RELAY_MIN:-49160}"
RELAY_MAX="${RELAY_MAX:-49200}"
MARK="# KLAP coturn (realtime/coturn/install.sh)"

say() { echo "  > $1"; }
die() { echo "  ! $1" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run as root: sudo bash $0 HOST"
[[ -n "$HOST" ]] || die "give the host name of the site: sudo bash $0 klap.example.org"
[[ -f "$LOCAL" ]] || die "no $LOCAL"

# 0. port 3478 must be free, or already ours
listener="$(ss -lunp 'sport = :3478' 2>/dev/null | tail -n +2 || true)"
if [[ -n "$listener" && "$listener" != *turnserver* ]]; then
  die "udp port 3478 is in use by another program: $listener"
fi
if [[ -f "$CONF" ]] && grep -q "static-auth-secret" "$CONF" && ! grep -q "$MARK" "$CONF"; then
  die "$CONF exists and is not from KLAP. Another site uses coturn: add KLAP to it by hand (docs/live.md)."
fi

# 1. coturn
if ! command -v turnserver >/dev/null; then
  say "apt install coturn"
  DEBIAN_FRONTEND=noninteractive apt-get install -y coturn >/dev/null
fi
if [[ -f /etc/default/coturn ]]; then
  sed -i 's/^#\?TURNSERVER_ENABLED=.*/TURNSERVER_ENABLED=1/' /etc/default/coturn
fi

# 2. certificate for TLS (port 5349), readable by the turnserver user
TLS=1
LIVE="/etc/letsencrypt/live/$HOST"
if [[ -f "$LIVE/fullchain.pem" && -f "$LIVE/privkey.pem" ]]; then
  say "certificate of $HOST for TURN over TLS"
  install -d -m 755 "$CERTS"
  mkdir -p "$(dirname "$HOOK")"
  cat > "$HOOK" <<EOF
#!/bin/sh
# copies the certificate of $HOST for coturn (realtime/coturn/install.sh)
install -m 644 "$LIVE/fullchain.pem" "$CERTS/fullchain.pem"
install -m 640 -g turnserver "$LIVE/privkey.pem" "$CERTS/privkey.pem" 2>/dev/null ||
  install -m 644 "$LIVE/privkey.pem" "$CERTS/privkey.pem"
systemctl restart coturn 2>/dev/null || true
EOF
  chmod 755 "$HOOK"
  RENEWED_LINEAGE="$LIVE" sh "$HOOK"
else
  TLS=0
  say "no certificate in $LIVE: TURN without TLS (port 5349 stays closed)"
fi

# 3. configuration; the secret stays the same when the script runs again
secret="$(sed -n 's/^static-auth-secret=//p' "$CONF" 2>/dev/null | head -1)"
[[ -n "$secret" ]] || secret="$(openssl rand -hex 32)"
[[ -f "$CONF" ]] && cp -p "$CONF" "$CONF.bak.$(date +%Y%m%d%H%M%S)"
external="$(curl -fsS4 --max-time 5 https://api.ipify.org 2>/dev/null || true)"
local_ip="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')"

say "write $CONF"
{
  echo "$MARK"
  echo "listening-port=3478"
  [[ $TLS -eq 1 ]] && echo "tls-listening-port=5349"
  echo "min-port=$RELAY_MIN"
  echo "max-port=$RELAY_MAX"
  # behind NAT (the server's own address is private), tell the public one
  if [[ -n "$external" && -n "$local_ip" && "$external" != "$local_ip" ]]; then
    echo "external-ip=$external/$local_ip"
  fi
  echo "fingerprint"
  echo "use-auth-secret"
  echo "static-auth-secret=$secret"
  echo "realm=$HOST"
  echo "server-name=$HOST"
  # a mesh of 8 people with video: 7 connections each
  echo "user-quota=16"
  echo "total-quota=200"
  echo "stale-nonce=600"
  if [[ $TLS -eq 1 ]]; then
    echo "cert=$CERTS/fullchain.pem"
    echo "pkey=$CERTS/privkey.pem"
    echo "no-tlsv1"
    echo "no-tlsv1_1"
  else
    echo "no-tls"
    echo "no-dtls"
  fi
  echo "no-cli"
  echo "no-multicast-peers"
  # never relay into the server's own network
  for range in 0.0.0.0-0.255.255.255 10.0.0.0-10.255.255.255 \
      100.64.0.0-100.127.255.255 127.0.0.0-127.255.255.255 \
      169.254.0.0-169.254.255.255 172.16.0.0-172.31.255.255 \
      192.0.0.0-192.0.0.255 192.168.0.0-192.168.255.255 \
      198.18.0.0-198.19.255.255 240.0.0.0-255.255.255.255 \
      ::1 fc00::-fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff \
      fe80::-febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff; do
    echo "denied-peer-ip=$range"
  done
  echo "syslog"
  echo "simple-log"
} > "$CONF"
chown root:turnserver "$CONF" 2>/dev/null || true
chmod 640 "$CONF"

systemctl enable coturn >/dev/null 2>&1 || true
systemctl restart coturn
sleep 1
systemctl is-active --quiet coturn || die "coturn does not run. See: journalctl -u coturn -n 50"

# 4. firewall
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  say "open the TURN ports in ufw"
  ufw allow 3478/udp >/dev/null
  ufw allow 3478/tcp >/dev/null
  [[ $TLS -eq 1 ]] && ufw allow 5349/tcp >/dev/null
  ufw allow "$RELAY_MIN:$RELAY_MAX/udp" >/dev/null
else
  say "ufw is not active. If a firewall (also one of the hosting provider) is in front of"
  say "this server, open: 3478 udp+tcp, 5349 tcp, $RELAY_MIN-$RELAY_MAX udp"
fi

# 5. Django
say "TURN_HOST and TURN_SECRET in settings_local.py"
python3 - "$LOCAL" "$HOST" "$secret" "$TLS" <<'EOF'
import re, sys
path, host, secret, tls = sys.argv[1:]
text = open(path).read()
text = re.sub(r"(?m)^(TURN_HOST|TURN_SECRET|TURN_TLS) *=.*\n?", "", text).rstrip("\n")
text += ("\n\n# voice and video between networks: coturn on this server"
         " (realtime/coturn/install.sh)\n"
         "TURN_HOST = %r\nTURN_SECRET = %r\nTURN_TLS = %s\n"
         % (host, secret, "True" if tls == "1" else "False"))
open(path, "w").write(text)
EOF
systemctl restart klap 2>/dev/null || say "restart the KLAP application yourself"

user="$(( $(date +%s) + 3600 )):test"
cred="$(printf '%s' "$user" | openssl dgst -binary -sha1 -hmac "$secret" | base64)"
say "done. Test from another computer (package coturn-utils or coturn):"
echo "      turnutils_uclient -y -u '$user' -w '$cred' $HOST"
say "or in a browser: https://webrtc.github.io/samples/src/content/peerconnection/trickle-ice/"
echo "      URI turn:$HOST:3478  username $user  password $cred  -> a 'relay' line must appear"
