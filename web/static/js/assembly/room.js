// Room client for the chatb relay (realtime/, from https://r-w-x.org/r/chatb.git).
//
// The relay protocol is chatb's: the server sends {"type":"init"} with our
// id and {"type":"info"} with the room's users; we send {"type":"cmd"} to
// join and set a nick; anything else is relayed to the room, or to one user
// when "to" is set. Payloads travel as JSON strings in "data".
//
// Media is a full mesh of RTCPeerConnections, like chatb, written against the
// current WebRTC API with the "perfect negotiation" pattern so tracks can be
// added, replaced and removed at any time without glare. Each peer also has a
// data channel for ascii frames.

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    function Emitter() {
        this._handlers = {};
    }

    Emitter.prototype = {
        on: function (type, handler) {
            (this._handlers[type] = this._handlers[type] || []).push(handler);
            return this;
        },
        emit: function (type) {
            var args = Array.prototype.slice.call(arguments, 1);
            (this._handlers[type] || []).forEach(function (handler) {
                handler.apply(null, args);
            });
        }
    };

    function Peer(room, id) {
        var _this = this;
        this.room = room;
        this.id = id;
        // the peer with the higher id gives way when both send offers
        this.polite = Number(room.id) > Number(id);
        this.makingOffer = false;
        this.ignoreOffer = false;
        this.senders = {};
        this.stream = new MediaStream();

        var pc = this.pc = new RTCPeerConnection({
            iceServers: room.iceServers
        });

        pc.onnegotiationneeded = async function () {
            try {
                _this.makingOffer = true;
                await pc.setLocalDescription();
                _this.signal({description: pc.localDescription});
            } catch (error) {
                console.warn("negotiation failed: " + error.name + ": " + error.message);
            } finally {
                _this.makingOffer = false;
            }
        };
        pc.onicecandidate = function (event) {
            if (event.candidate) {
                _this.signal({candidate: event.candidate});
            }
        };
        pc.oniceconnectionstatechange = function () {
            if (pc.iceConnectionState === "failed") {
                pc.restartIce();
            }
            room.emit("peerstate", _this.id, pc.iceConnectionState);
        };
        pc.ontrack = function (event) {
            var track = event.track;
            _this.stream.addTrack(track);
            // a replaced or removed sender track shows up here as mute
            track.onmute = track.onunmute = function () {
                room.emit("stream", _this.id, _this.stream);
            };
            track.onended = function () {
                _this.stream.removeTrack(track);
                room.emit("stream", _this.id, _this.stream);
            };
            room.emit("stream", _this.id, _this.stream);
        };

        // Only the impolite side starts. When both sides open their channel
        // and tracks at once, their first offers collide, and ICE candidates
        // sent during the collision can be lost for good. The polite side
        // starts when the first offer has arrived (handleSignal).
        this.started = false;
        if (!this.polite) {
            this.start();
        }

        // A connection that is still not up gets a new try: fresh
        // candidates, and a new offer when the last one got no answer (a
        // lost offer or answer would otherwise leave us waiting for good).
        // The wait doubles after each try, up to a minute; it never stops.
        this.backoff = FIRST_TRY;
        this.nextTry = Date.now() + this.backoff;
        this.watchdog = setInterval(function () {
            if (_this.isConnected()) {
                _this.backoff = FIRST_TRY;
                _this.nextTry = Date.now() + _this.backoff;
            } else if (!_this.polite && Date.now() >= _this.nextTry) {
                _this.nextTry = Date.now() + _this.backoff;
                _this.backoff = Math.min(_this.backoff * 2, LAST_TRY);
                _this.retry();
            }
        }, 2000);
    }

    var FIRST_TRY = 10000, LAST_TRY = 60000;

    Peer.prototype = {
        isConnected: function () {
            var pc = this.pc,
                state = pc.connectionState || pc.iceConnectionState;
            return state === "connected" || state === "completed";
        },

        retry: async function () {
            var pc = this.pc;
            try {
                if (pc.signalingState === "have-local-offer") {
                    await pc.setLocalDescription({type: "rollback"});
                }
                if (pc.signalingState === "stable") {
                    pc.restartIce();  // fires negotiationneeded: a new offer
                }
            } catch (error) {
                console.warn("retry failed: " + error.name + ": " + error.message);
            }
        },

        start: function () {
            var _this = this, room = this.room;
            this.started = true;
            // negotiated: both sides create the same channel, nobody announces it
            this.channel = this.pc.createDataChannel("klap", {negotiated: true, id: 0});
            this.channel.onmessage = function (event) {
                var message;
                try {
                    message = JSON.parse(event.data);
                } catch (e) {
                    return;
                }
                room.emit(message.type, _this.id, message.data);
            };
            this.channel.onopen = function () {
                room.emit("channel", _this.id, true);
            };
            this.channel.onclose = function () {
                room.emit("channel", _this.id, false);
            };
            this.syncTracks();
        },

        signal: function (data) {
            this.room.sendTo(this.id, "rtc", data);
        },

        handleSignal: async function (data) {
            var pc = this.pc;
            try {
                if (data.description) {
                    var description = data.description,
                        collision = description.type === "offer" &&
                            (this.makingOffer || pc.signalingState !== "stable");
                    this.ignoreOffer = !this.polite && collision;
                    if (this.ignoreOffer) {
                        return;
                    }
                    await pc.setRemoteDescription(description);
                    if (!this.started) {
                        this.start();
                    }
                    if (description.type === "offer") {
                        await pc.setLocalDescription();
                        this.signal({description: pc.localDescription});
                    }
                } else if (data.candidate) {
                    try {
                        await pc.addIceCandidate(data.candidate);
                    } catch (error) {
                        if (!this.ignoreOffer) {
                            throw error;
                        }
                    }
                }
            } catch (error) {
                console.warn("signalling failed: " + error.name + ": " + error.message);
            }
        },

        // match what we send to room.tracks; replaceTrack needs no
        // renegotiation, so switching mic or camera on and off is cheap
        syncTracks: function () {
            var _this = this, tracks = this.room.tracks;
            if (!this.started) {
                return;
            }
            ["audio", "video"].forEach(function (kind) {
                var track = tracks[kind], sender = _this.senders[kind];
                if (track && !sender) {
                    _this.senders[kind] = _this.pc.addTrack(
                        track, _this.room.localStream);
                } else if (sender && sender.track !== track) {
                    sender.replaceTrack(track || null);
                }
            });
        },

        send: function (type, data) {
            if (!this.channel || this.channel.readyState !== "open") {
                return false;
            }
            try {
                this.channel.send(JSON.stringify({type: type, data: data}));
            } catch (e) {
                return false;
            }
            return true;
        },

        close: function () {
            clearInterval(this.watchdog);
            this.channel && this.channel.close();
            this.pc.close();
        }
    };

    function Room(options) {
        Emitter.call(this);
        this.name = options.room;
        this.url = Room.resolveUrl(options.wsUrl);
        this.iceServers = options.iceServers || [];
        this.nick = options.nick || "";
        this.id = null;
        this.users = {};
        this.peers = {};
        this.tracks = {audio: null, video: null};
        this.localStream = new MediaStream();
        this.retry = 1000;
        this.reconnectTimer = null;
        this.keepalive = null;
        this.stopped = false;
        // listen: only hear and say "changed" in this room, as nobody
        // (no tile, no call); a space listens to the map of its claim
        this.listen = !!options.listen;
        if (this.listen) {
            this.nick = LISTENER;
        }
        this.tab = tabKey(false) + (this.listen ? ":listen" : "");
        var _this = this;
        // a phone that comes back to the page reconnects now, not after
        // the back-off
        document.addEventListener("visibilitychange", function () {
            if (!document.hidden && _this.reconnectTimer && !_this.stopped) {
                clearTimeout(_this.reconnectTimer);
                _this.reconnectTimer = null;
                _this.retry = 1000;
                _this.connect();
            }
        });
    }

    // A key for this tab. It stays while the tab lives, also when the page
    // is loaded again, so the relay can drop the old connection of the same
    // tab (a page that was left without closing its socket). Without
    // sessionStorage the key lives as long as the page.
    var TAB_KEY = "klap.room.tab";

    function tabKey(fresh) {
        var key = null;
        try {
            key = fresh ? null : sessionStorage.getItem(TAB_KEY);
        } catch (e) {}
        if (!key) {
            key = Math.random().toString(36).slice(2) + Date.now().toString(36);
            try {
                sessionStorage.setItem(TAB_KEY, key);
            } catch (e) {}
        }
        return key;
    }

    // the name of a page that only listens; never shown as a person
    var LISTENER = "\u0000listen";

    // Keepalive: a ping every PING_EVERY. A relay that answers with pong is
    // expected to answer again; with no message for SILENT_AFTER the
    // connection is dead (a phone that changed network, a proxy), and we
    // reconnect. Older relays do not answer, and then nothing changes.
    var PING_EVERY = 25000, SILENT_AFTER = 60000;

    Room.resolveUrl = function (url) {
        var protocol = location.protocol === "https:" ? "wss:" : "ws:";
        if (!url) {
            return protocol + "//" + location.host + "/_rooms";
        }
        if (url.charAt(0) === ":") {
            return protocol + "//" + location.hostname + url;
        }
        return url;
    };

    Room.prototype = Object.create(Emitter.prototype);

    Room.prototype.connect = function () {
        var _this = this, ws;
        if (!this.pageBound) {
            this.pageBound = true;
            // leave the room with the page, and come back with it (the
            // back/forward cache of the browser can keep a page alive)
            window.addEventListener("pagehide", function () {
                _this.close();
            });
            window.addEventListener("pageshow", function (event) {
                if (event.persisted && _this.stopped && !_this.replaced) {
                    _this.stopped = false;
                    _this.retry = 1000;
                    _this.connect();
                }
            });
        }
        if (this.ws && this.ws.readyState <= WebSocket.OPEN) {
            return;  // already connecting or open
        }
        this.stopped = false;
        try {
            ws = this.ws = new WebSocket(this.url);
        } catch (error) {
            this.emit("status", "offline");
            return;
        }
        this.emit("status", "connecting");

        ws.onopen = function () {
            _this.retry = 1000;
            _this.lastSeen = Date.now();
            _this.pongs = false;
            clearInterval(_this.keepalive);
            _this.keepalive = setInterval(function () {
                if (_this.ws !== ws || ws.readyState !== WebSocket.OPEN) {
                    return;
                }
                if (_this.pongs && Date.now() - _this.lastSeen > SILENT_AFTER) {
                    ws.close();
                    return;
                }
                ws.send(JSON.stringify({type: "cmd", data: JSON.stringify({action: "ping"})}));
            }, PING_EVERY);
        };
        ws.onmessage = function (event) {
            var message = JSON.parse(event.data), data = message.data;
            _this.lastSeen = Date.now();
            if (message.type === "pong") {
                _this.pongs = true;
                return;
            }
            if (message.type === "init") {
                _this.id = data;
                _this.command("client", _this.tab);
                _this.command("nick", _this.nick);
                _this.command("join", _this.name);
                _this.emit("status", "live");
                return;
            }
            if (message.type === "info") {
                _this.updateUsers(JSON.parse(data).users || {});
                return;
            }
            if (message.type === "replaced" && _this.listen) {
                // a copied tab listens too: this one takes a key of its own
                _this.tab = Math.random().toString(36).slice(2) + ":listen";
                _this.ws = null;
                setTimeout(function () {
                    _this.connect();
                }, 1000);
                return;
            }
            if (message.type === "replaced") {
                // this tab is in the room again with a newer page
                _this.replaced = true;
                _this.stop();
                _this.showReplaced();
                return;
            }
            try {
                data = data ? JSON.parse(data) : null;
            } catch (e) {
                return;
            }
            if (message.type === "rtc") {
                var peer = _this.peers[message.from];
                peer && peer.handleSignal(data);
                return;
            }
            _this.emit(message.type, message.from, data);
        };
        ws.onclose = function () {
            if (_this.ws !== ws || _this.stopped) {
                return;  // an older connection, or we closed it
            }
            clearInterval(_this.keepalive);
            _this.id = null;
            _this.updateUsers({});
            _this.emit("status", "offline");
            clearTimeout(_this.reconnectTimer);
            _this.reconnectTimer = setTimeout(function () {
                _this.reconnectTimer = null;
                _this.connect();
            }, _this.retry);
            _this.retry = Math.min(_this.retry * 2, 30000);
        };
    };

    // stop: no reconnect until connect() is called again
    Room.prototype.stop = function () {
        this.stopped = true;
        clearInterval(this.keepalive);
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
        var ws = this.ws;
        if (ws && ws.readyState <= WebSocket.OPEN) {
            try {
                ws.close(1000);
            } catch (e) {}
        }
        this.id = null;
        this.updateUsers({});
        this.emit("status", "offline");
    };

    // leave the room now: the others see us go at once
    Room.prototype.close = function () {
        if (this.isOpen()) {
            this.command("leave");
        }
        this.stop();
    };

    Room.prototype.showReplaced = function () {
        var _this = this, box = document.createElement("div"),
            text = document.createElement("p"),
            button = document.createElement("button");
        box.className = "room-replaced";
        box.setAttribute("role", "alert");
        text.textContent = gettext("This space is open in another tab of this browser. Only one tab can take part.");
        button.type = "button";
        button.textContent = gettext("use it here");
        button.addEventListener("click", function () {
            box.parentNode && box.parentNode.removeChild(box);
            _this.replaced = false;
            _this.tab = tabKey(true) + (_this.listen ? ":listen" : "");  // a tab copied with its key
            _this.retry = 1000;
            _this.connect();
        });
        box.appendChild(text);
        box.appendChild(button);
        document.body.appendChild(box);
    };

    Room.prototype.updateUsers = function (all) {
        var _this = this, joined = [], users = {};
        // pages that only listen are nobody: no tile, no call
        Object.keys(all).forEach(function (id) {
            if (!all[id] || all[id].name !== LISTENER) {
                users[id] = all[id];
            }
        });
        if (this.listen) {
            this.users = users;
            this.emit("users", users, []);
            return;
        }
        Object.keys(users).forEach(function (id) {
            if (id !== _this.id && !_this.peers[id]) {
                _this.peers[id] = new Peer(_this, id);
                joined.push(id);
            }
        });
        Object.keys(this.peers).forEach(function (id) {
            if (!users[id]) {
                _this.peers[id].close();
                delete _this.peers[id];
                _this.emit("left", id);
            }
        });
        this.users = users;
        this.emit("users", users, joined);
    };

    Room.prototype.isOpen = function () {
        return this.ws && this.ws.readyState === WebSocket.OPEN && this.id;
    };

    Room.prototype.raw = function (message) {
        if (this.isOpen()) {
            this.ws.send(JSON.stringify(message));
        }
    };

    Room.prototype.command = function (action, data) {
        this.raw({type: "cmd", data: JSON.stringify({action: action, data: data})});
    };

    Room.prototype.setNick = function (nick) {
        this.nick = nick;
        this.command("nick", nick);
    };

    // to everyone else in the room, through the relay
    Room.prototype.broadcast = function (type, data) {
        this.raw({type: type, data: JSON.stringify(data)});
    };

    Room.prototype.sendTo = function (id, type, data) {
        this.raw({type: type, to: id, data: JSON.stringify(data)});
    };

    // to everyone else, peer to peer where a data channel is open and
    // through the relay otherwise; returns nothing, frames are best effort
    Room.prototype.sendFrame = function (type, data, relay) {
        var _this = this;
        Object.keys(this.peers).forEach(function (id) {
            if (!_this.peers[id].send(type, data) && relay) {
                _this.sendTo(id, type, data);
            }
        });
    };

    Room.prototype.setTrack = function (kind, track) {
        var _this = this, old = this.tracks[kind];
        if (old === track) {
            return;
        }
        if (old) {
            this.localStream.removeTrack(old);
        }
        if (track) {
            this.localStream.addTrack(track);
        }
        this.tracks[kind] = track;
        Object.keys(this.peers).forEach(function (id) {
            _this.peers[id].syncTracks();
        });
    };

    Room.LISTENER = LISTENER;
    assembly.Room = Room;
})(window.arguman = window.arguman || {});
