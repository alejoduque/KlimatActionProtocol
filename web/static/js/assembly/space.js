// A space: a group behind one secret link, with chat, shared files, notes,
// voice and video, and the history of each session.
//
// Everything that must last goes to Django. The relay (room.js) only says
// "something changed, look again", so nothing is lost when it drops a message;
// a slow poll covers those cases. Text from people is only ever put in the
// page with textContent. The one exception is the Markdown of the server,
// which render_markdown has made safe.

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var POLL_EVERY = 30000,
        MAX_UPLOADS = 2,
        REFRESH_DELAY = 150,
        NEAR_BOTTOM = 80;

    function el(tag, className, text) {
        var element = document.createElement(tag);
        if (className) {
            element.className = className;
        }
        if (text !== undefined && text !== null) {
            element.textContent = text;
        }
        return element;
    }

    function button(className, text, handler) {
        var element = el("button", className, text);
        element.type = "button";
        if (handler) {
            element.addEventListener("click", handler);
        }
        return element;
    }

    function $(id) {
        return document.getElementById(id);
    }

    function storage(key, value) {
        try {
            if (value === undefined) {
                return sessionStorage.getItem(key);
            }
            if (value === null) {
                sessionStorage.removeItem(key);
            } else {
                sessionStorage.setItem(key, value);
            }
        } catch (e) {
            return null;
        }
    }

    function formatSize(bytes) {
        if (bytes < 1024) {
            return bytes + " B";
        }
        if (bytes < 1024 * 1024) {
            return Math.round(bytes / 1024) + " KB";
        }
        return (bytes / 1024 / 1024).toFixed(1) + " MB";
    }

    function formatTime(iso) {
        var date = new Date(iso);
        return date.toLocaleDateString() + " " +
            date.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    }

    function hasFiles(event) {
        var types = event.dataTransfer && event.dataTransfer.types;
        return types && Array.prototype.indexOf.call(types, "Files") !== -1;
    }

    function Space(config) {
        this.config = config;
        this.urls = config.urls;
        this.name = config.name;
        this.named = !!config.named;  // false: asked for a name before the chat
        this.state = {sessions: [], categories: [], current: null};
        this.sessionId = null;
        this.itemCache = {};
        this.lastMessage = 0;
        this.uploads = [];
        this.activeUploads = 0;
        this.noteTakers = {};
        this.takingNotes = false;
        this.timers = {};
    }

    Space.prototype = {
        start: function () {
            var _this = this, config = this.config;

            var room = this.room = new assembly.Room({
                room: config.room, wsUrl: config.wsUrl,
                iceServers: config.iceServers, nick: this.name
            });
            this.presence = new assembly.Presence($("live-strip"), {
                room: room,
                name: this.name,
                named: this.named,
                userId: config.userId,
                compact: true,
                onColours: function () {
                    if (_this.carets) {
                        _this.carets.renderSoon();
                    }
                    if (_this.board && _this.board.recolourHands) {
                        _this.board.recolourHands();
                    }
                },
                onName: function (name) {
                    _this.setName(name);
                },
                writingLabel: function (id) {
                    return _this.isTakingNotes(id) ? gettext("taking notes") : null;
                },
                extraState: function () {
                    return _this.together ? _this.together.state() : {};
                },
                handLabel: function (id) {
                    return _this.together ? _this.together.handLabel(id) : null;
                },
                onState: function () {
                    if (_this.together) {
                        _this.together.render();
                    }
                    _this.updateMoves();
                },
                onGoto: function () {}
            });
            // a hand, the queue, the quiet round, who was not heard yet
            var voices = document.createElement("div");
            voices.className = "strip-voices";
            var strip = $("live-strip");
            strip.insertBefore(voices, strip.children[1] || null);
            this.together = new assembly.Together({
                room: room, presence: this.presence, element: voices,
                quiet: $("quiet-box"),
                session: function () {
                    return _this.sessionId;
                },
                notify: function (text) {
                    _this.notify(text);
                },
                post: function (text) {
                    _this.outline.postDraft(text);
                },
                onChange: function () {
                    _this.updateMoves();
                }
            });
            // a phone has no room for the notes and the chat together
            $("space-centre").addEventListener("focusin", function (event) {
                if (event.target.tagName === "TEXTAREA" && window.matchMedia &&
                        window.matchMedia("(max-width: 860px)").matches &&
                        _this.chatSplit && !_this.chatSplit.folded) {
                    _this.chatSplit.setFolded(true);
                }
            });
            // writing in the notes or the chat: this person was heard
            ["claim-outline", "chat-form"].forEach(function (id) {
                $(id).addEventListener(id === "chat-form" ? "submit" : "input", function () {
                    _this.together.heard();
                });
            });
            // a click in a "[title](#doc-ID)" line of the notes opens it
            $("pad-text").addEventListener("click", function () {
                var text = this.value, at = this.selectionStart,
                    found, pattern = /\[[^\]\n]*\]\(#doc-(\d+)\)/g;
                if (this.selectionEnd !== at) {
                    return;
                }
                while ((found = pattern.exec(text))) {
                    if (found.index <= at && at <= found.index + found[0].length) {
                        _this.openItem(Number(found[1]));
                        return;
                    }
                }
            });
            this.pad = new assembly.Pad({
                room: room,
                textarea: $("pad-text"),
                csrfToken: config.csrfToken,
                url: function (session) {
                    return _this.urlFor("pad", session);
                },
                onStatus: function (text) {
                    $("pad-status").textContent = text;
                },
                onChange: function () {
                    _this.updateMoves();
                },
                onDoc: function (doc, session) {
                    _this.board.attach(doc, session);
                    if (_this.carets) {
                        _this.carets.attach(doc);
                    }
                    if (_this.outline) {
                        _this.outline.sessionChanged();
                    }
                    if (_this.together) {
                        // "heard" belongs to a session
                        _this.presence.sendState();
                        _this.together.render();
                    }
                },
                renderText: function () {
                    return _this.outline ? _this.outline.renderText() : _this.pad.text.toString();
                }
            });
            this.board = new assembly.Board({
                element: $("board"), tools: $("board-tools"),
                relations: config.relations,
                item: function (id) {
                    return _this.itemCache[id] || null;
                },
                sessionDocs: function () {
                    return _this.sessionDocs();
                },
                openItem: function (id) {
                    _this.showPane("library");
                    _this.openItem(id);
                },
                notify: function (text) {
                    _this.notify(text);
                },
                name: function () {
                    return _this.name || "";
                },
                selectedNotes: function () {
                    var text = _this.notesSelection || "";
                    _this.notesSelection = "";
                    return text;
                },
                onChange: function () {
                    _this.updateMoves();
                },
                planDate: function (title) {
                    _this.openDate("board", title);
                }
            });
            this.bindCentre();
            // the claim of the space and its reasons, in the notes
            this.outline = new assembly.Outline({
                config: config, space: this, pad: this.pad, room: room,
                head: $("claim-head"), list: $("outline-reasons"),
                orphans: $("outline-orphans"), main: $("pad-text"),
                spaceName: function () {
                    return _this.state && _this.state.name || config.spaceName || "";
                },
                onActive: function (textarea) {
                    if (_this.moves) {
                        _this.moves.options.textarea = textarea;
                    }
                },
                onChange: function () {
                    _this.updateMoves();
                }
            });
            this.moves = new assembly.NoteMoves({
                relations: config.relations,
                row: $("pad-moves"), next: $("pad-next"), aid: $("pad-aid"),
                view: document.querySelector("#space-centre .notes-view"),
                textarea: $("pad-text"),
                insert: function (text) {
                    if (_this.sessionId) {
                        _this.outline.insertLine(text);
                        return;
                    }
                    _this.ensureSession().then(function () {
                        _this.outline.insertLine(text);
                    }).catch(function () {});
                },
                openItem: function (id) {
                    _this.showPane("library");
                    _this.openItem(id);
                },
                openBoard: function () {
                    _this.showBoard(true);
                },
                planDate: function (title) {
                    _this.openDate("notes", title);
                }
            });

            // each person's colour: a block where they write, a hand on the board
            var colourOf = function (id) {
                    return _this.presence.colourOf(id);
                },
                nameOf = function (id) {
                    return _this.presence.name(id);
                };
            this.carets = new assembly.Carets({
                room: room, root: $("claim-outline"), pad: this.pad,
                colourOf: colourOf, nameOf: nameOf
            });
            this.board.bindHands({room: room, colourOf: colourOf, nameOf: nameOf});

            this.bindRoom();
            this.bindLayout();
            this.bindPage();
            this.bindName();
            this.bindChat();
            this.bindLibrary();
            this.bindPadHistory();
            this.bindSummary();
            this.refreshState().then(function () {
                _this.loadChat(true);
                _this.loadLibrary();
            });
            room.connect();
            setInterval(function () {
                _this.refreshAll();
            }, POLL_EVERY);
        },

        urlFor: function (name, id) {
            return this.urls[name].replace("{id}", id);
        },

        // --------------------------------------------------------- requests

        request: function (url, options) {
            options.credentials = "same-origin";
            return fetch(url, options).catch(function () {
                throw new Error(gettext("The connection failed."));
            }).then(function (response) {
                return response.json().catch(function () {
                    return {};
                }).then(function (data) {
                    if (!response.ok) {
                        throw new Error(data.error || interpolate(
                            gettext("That did not work (error %(status)s). Try again."),
                            {status: response.status}, true));
                    }
                    return data;
                });
            });
        },

        get: function (url) {
            return this.request(url, {});
        },

        post: function (url, data) {
            data = data || {};
            data.name = this.name;
            return this.request(url, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": this.config.csrfToken
                },
                body: JSON.stringify(data)
            });
        },

        notify: function (text) {
            var note = $("space-notice");
            note.textContent = text;
            note.hidden = false;
            clearTimeout(this.timers.notice);
            this.timers.notice = setTimeout(function () {
                note.hidden = true;
            }, 6000);
        },

        fail: function (error) {
            this.notify(error.message);
        },

        // --------------------------------------------------------- the relay

        announce: function (what) {
            this.room.broadcast("changed", {what: what});
        },

        refreshSoon: function (what) {
            var _this = this;
            clearTimeout(this.timers[what]);
            this.timers[what] = setTimeout(function () {
                if (what === "chat") {
                    _this.loadChat(false);
                } else if (what === "library") {
                    _this.loadLibrary();
                    _this.loadChat(true);
                    _this.refreshState();
                } else {
                    _this.refreshState();
                }
            }, REFRESH_DELAY);
        },

        refreshAll: function () {
            this.refreshState();
            this.loadChat(false);
            this.loadLibrary();
        },

        bindRoom: function () {
            var _this = this, room = this.room;

            room.on("changed", function (from, data) {
                _this.refreshSoon(data && data.what || "library");
            });
            room.on("status", function (status) {
                if (status === "live") {
                    _this.refreshAll();  // what was missed while offline
                }
            });
            room.on("users", function (users, joined) {
                Object.keys(_this.noteTakers).forEach(function (id) {
                    if (!users[id]) {
                        delete _this.noteTakers[id];
                    }
                });
                joined.filter(function (id) {
                    return id !== room.id;
                }).forEach(function (id) {
                    // people who arrive later must also know
                    if (_this.takingNotes) {
                        room.sendTo(id, "taking-notes", {on: true});
                    }
                    if (_this.shown) {
                        room.sendTo(id, "show", {item: _this.shown});
                    }
                });
                _this.updateNoteTakers();
            });
            room.on("taking-notes", function (from, data) {
                if (data && data.on) {
                    _this.noteTakers[from] = true;
                } else {
                    delete _this.noteTakers[from];
                }
                _this.updateNoteTakers();
            });
            room.on("show", function (from, data) {
                if (data && typeof data.item === "number") {
                    var person = _this.presence.name(from) || gettext("someone");
                    _this.notify(interpolate(gettext("%(name)s shows a document to everyone"),
                                             {name: person}, true));
                    _this.openItem(data.item);
                }
            });
        },

        // ------------------------------------------------- sessions and page

        // Without an open meeting, the notes and the board are ready anyway:
        // the first touch starts a meeting (titled with the date), so nobody
        // has to press "start". Looking does not start one.
        ensureSession: function () {
            var _this = this;
            if (this.sessionId) {
                return Promise.resolve(this.sessionId);
            }
            if (this.starting) {
                return this.starting;
            }
            if (!this.requireName()) {
                return Promise.reject(new Error("name"));
            }
            var due = this.dueMeeting(), typed = $("pad-text").value;
            this.starting = this.post(this.urls.sessionNew, {
                title: "", meeting: due ? due.id : null
            }).then(function (data) {
                var id = data.session.id;
                _this.announce("session");
                _this.selectSession(id);
                // what was typed before the meeting opened goes into it
                if (typed.trim()) {
                    _this.pad.appendLine(id, typed);
                }
                return _this.refreshState().then(function () {
                    return id;
                });
            });
            this.starting.then(function () {
                _this.starting = null;
            }, function () {
                _this.starting = null;
            });
            return this.starting;
        },

        bindAutoSession: function () {
            var _this = this;
            function start() {
                if (!_this.sessionId) {
                    _this.ensureSession().then(function () {
                        var text = $("pad-text");
                        text.focus();
                        text.setSelectionRange(text.value.length, text.value.length);
                    }).catch(function () {});
                }
            }
            $("pad-text").addEventListener("focus", start);
            $("board").addEventListener("pointerdown", start, true);
        },

        // the "save" and "more" menus: one open at a time; Escape or a
        // click outside closes them
        bindMenus: function () {
            var menus = Array.prototype.slice.call(document.querySelectorAll(".space-menu"));
            function closeAll(except) {
                menus.forEach(function (menu) {
                    if (menu !== except) {
                        menu.open = false;
                    }
                });
            }
            menus.forEach(function (menu) {
                menu.addEventListener("toggle", function () {
                    if (menu.open) {
                        closeAll(menu);
                    }
                });
                // a choice in "save" closes it
                menu.querySelector(".space-menu-panel").addEventListener("click", function (event) {
                    if (menu.id === "save-menu" && event.target.closest("a, button")) {
                        setTimeout(function () {
                            menu.open = false;
                        }, 50);
                    }
                });
            });
            document.addEventListener("click", function (event) {
                if (!event.target.closest(".space-menu")) {
                    closeAll(null);
                }
            });
            document.addEventListener("keydown", function (event) {
                if (event.key === "Escape") {
                    closeAll(null);
                }
            });
        },

        bindPage: function () {
            var _this = this;

            function startSession(meeting) {
                if (!_this.requireName()) {
                    return;
                }
                // a planned meeting that is due becomes the session
                meeting = meeting && meeting.id ? meeting : $("session-title").value.trim() ? null : _this.dueMeeting();
                _this.post(_this.urls.sessionNew, {title: $("session-title").value,
                                                   meeting: meeting ? meeting.id : null})
                    .then(function (data) {
                        $("session-title").value = "";
                        _this.announce("session");
                        _this.selectSession(data.session.id);
                        return _this.refreshState();
                    }).then(function () {
                        $("pad-text").focus();
                    }).catch(_this.fail.bind(_this));
            }
            this.startSession = startSession;
            $("session-start").addEventListener("click", function () {
                startSession();
            });
            this.bindAutoSession();
            this.bindMenus();
            $("copy-all").addEventListener("click", function () {
                var text = _this.outline ? _this.outline.renderText() : $("pad-text").value;
                (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject())
                    .then(function () {
                        _this.notify(gettext("Copied."));
                    }).catch(function () {
                        window.prompt(gettext("Copy this text:"), text);
                    });
            });
            this.bindMeetings();
            $("session-title").addEventListener("keydown", function (event) {
                if (event.key === "Enter") {
                    startSession();
                }
            });

            // the panes fill the window under what is above them, so the line
            // to write in stays in view
            function fit() {
                var top = Math.round($("space-panes").getBoundingClientRect().top +
                                     window.pageYOffset);
                if (top !== _this.panesTop) {
                    _this.panesTop = top;
                    document.documentElement.style.setProperty("--panes-top", top + "px");
                }
            }
            fit();
            window.addEventListener("resize", fit);
            if (window.ResizeObserver) {
                new ResizeObserver(fit).observe($("space"));
            }

            $("session-end").addEventListener("click", function () {
                var current = _this.state.current;
                if (!current || !window.confirm(gettext("End this meeting for everyone? Its notes stay; the next meeting starts on a clean page."))) {
                    return;
                }
                _this.stopTakingNotes();
                _this.post(_this.urlFor("sessionEnd", current)).then(function () {
                    _this.announce("session");
                    return _this.refreshState();
                }).catch(_this.fail.bind(_this));
            });
            $("session-select").addEventListener("change", function (event) {
                _this.selectSession(Number(event.target.value) || null);
            });
            this.bindRename();
            $("copy-link").addEventListener("click", function () {
                var link = location.origin + location.pathname;
                (navigator.clipboard ? navigator.clipboard.writeText(link) : Promise.reject())
                    .then(function () {
                        _this.notify(gettext("The link is copied. Whoever has it can enter this space."));
                    })
                    .catch(function () {
                        window.prompt(gettext("The link of this space:"), link);
                    });
            });
            if (this.config.canManage) {
                $("rotate-link").hidden = false;
                $("rotate-link").addEventListener("click", function () {
                    if (!window.confirm(gettext("Make a new link? The old link stops working, and everyone needs the new one."))) {
                        return;
                    }
                    _this.post(_this.urls.rotate).then(function (data) {
                        location.href = data.url;
                    }).catch(_this.fail.bind(_this));
                });
            }

        },

        // the name of the space, in place; the address follows it
        bindRename: function () {
            var _this = this, form = $("space-rename-form"), input = $("space-rename-input");
            function close() {
                form.hidden = true;
                $("space-name").hidden = false;
                $("space-rename").hidden = false;
            }
            $("space-rename").addEventListener("click", function () {
                input.value = $("space-name").textContent;
                form.hidden = false;
                $("space-name").hidden = true;
                $("space-rename").hidden = true;
                input.focus();
                input.select();
            });
            $("space-rename-cancel").addEventListener("click", close);
            input.addEventListener("keydown", function (event) {
                if (event.key === "Escape") {
                    close();
                }
            });
            form.addEventListener("submit", function (event) {
                event.preventDefault();
                var name = input.value.trim();
                if (!name) {
                    return;
                }
                _this.post(_this.urls.rename, {name: name}).then(function (data) {
                    close();
                    _this.showName(data.name, data.url);
                    _this.announce("state");
                }).catch(_this.fail.bind(_this));
            });
        },

        showName: function (name, url) {
            if (!name) {
                return;
            }
            $("space-name").textContent = name;
            document.title = name + " | KLAP";
            if (url && url !== location.pathname && window.history && history.replaceState) {
                history.replaceState(history.state, "", url + location.search + location.hash);
            }
        },

        // the group that keeps the space (ParaNarra, for example)
        renderGroup: function () {
            var _this = this, line = $("space-group"), config = this.config,
                mine = config.groups || [];
            line.textContent = "";
            if (config.group) {
                line.appendChild(document.createTextNode(
                    interpolate(gettext("kept by %(group)s"), {group: config.group}, true)));
            }
            mine.forEach(function (group) {
                line.appendChild(document.createTextNode(" "));
                if (group.name === config.group) {
                    var list = el("a", null, gettext("its spaces"));
                    list.href = _this.urls.groupSpaces.replace("{id}", group.id);
                    line.appendChild(list);
                    line.appendChild(document.createTextNode(" "));
                    line.appendChild(button("link", gettext("let go"), function () {
                        _this.setGroup(null);
                    }));
                } else {
                    line.appendChild(button("link",
                        interpolate(gettext("keep under %(group)s"), {group: group.name}, true),
                        function () {
                            _this.setGroup(group);
                        }));
                }
            });
            line.hidden = !line.childNodes.length;
        },

        setGroup: function (group) {
            var _this = this;
            this.post(this.urls.group, {group: group ? group.id : null}).then(function (data) {
                _this.config.group = data.group;
                _this.config.canManage = _this.config.canManage || !!data.group;
                _this.renderGroup();
                _this.notify(data.group
                    ? interpolate(gettext("The members of %(group)s keep this space now."), {group: data.group}, true)
                    : gettext("No group keeps this space now."));
            }).catch(this.fail.bind(this));
        },

        // ------------------------------------------------------------ layout

        // The notes and the documents side by side (one above the other on
        // a phone), and the chat as a band under them. The band and the
        // documents change size with their handles, and fold away.
        bindLayout: function () {
            var _this = this, panes = $("space-panes"), work = $("space-work"),
                narrow = window.matchMedia ? window.matchMedia("(max-width: 860px)") : {matches: false};

            this.bindStrip();

            this.chatSplit = new assembly.Split($("chat-handle"), {
                name: "chat",
                axis: "y",
                grow: -1,
                min: 90,
                max: function () {
                    return Math.max(120, panes.clientHeight - 140);
                },
                initial: function () {
                    return Math.round(panes.clientHeight * (narrow.matches ? 0.5 : 0.24));
                },
                // on a phone the notes come first; a new guest needs the chat
                folded: narrow.matches && this.named,
                apply: function (size, folded) {
                    panes.style.setProperty("--chat-height", size + "px");
                    panes.classList.toggle("chat-folded", folded);
                    var fold = $("chat-fold");
                    fold.textContent = fold.getAttribute(folded ? "data-show" : "data-hide");
                    fold.setAttribute("aria-expanded", !folded);
                    if (!folded) {
                        _this.unread = 0;
                        var list = $("chat-messages");
                        list.scrollTop = list.scrollHeight;
                    }
                    _this.renderChatHandle(folded);
                }
            });
            $("chat-fold").addEventListener("click", function () {
                _this.chatSplit.toggle();
            });

            this.workSplit = new assembly.Split($("work-split"), {
                name: "documents",
                axis: "x",
                grow: -1,
                min: 220,
                max: function () {
                    return Math.max(240, work.clientWidth - 260);
                },
                initial: function () {
                    return Math.round(work.clientWidth * 0.32);
                },
                apply: function (size, folded) {
                    work.style.setProperty("--docs-width", size + "px");
                    if (folded && work.classList.contains("notes-folded")) {
                        _this.setNotesFolded(false);
                    }
                    work.classList.toggle("docs-folded", folded);
                    _this.renderFolds();
                }
            });
            this.setNotesFolded(storage("klap.space.notes-folded") === "1", true);
            document.querySelector('[data-fold="docs"]').addEventListener("click", function () {
                _this.workSplit.toggle();
            });
            document.querySelector('[data-fold="notes"]').addEventListener("click", function () {
                _this.setNotesFolded(!work.classList.contains("notes-folded"));
            });

            window.addEventListener("resize", function () {
                _this.chatSplit.refit();
                _this.workSplit.refit();
                _this.stripSplit.refit();
            });
        },

        // The people on the right: drag its edge to make the cameras bigger
        // (wide, they make a gallery), double-click it or press "fold" to
        // fold it to a thin band, and "people" to open it again. Only on a
        // wide screen; on a phone the people are a band at the bottom.
        bindStrip: function () {
            var _this = this, page = document.documentElement, strip = $("live-strip"),
                head = strip.querySelector(".strip-head");

            var fold = document.createElement("button");
            fold.type = "button";
            fold.className = "link strip-collapse";
            fold.textContent = gettext("fold") + " \u25b8";
            fold.title = gettext("Fold the people to a thin band. Drag the edge of the band to make the cameras bigger.");
            if (head) {
                head.appendChild(fold);
            }
            var unfold = document.createElement("button");
            unfold.type = "button";
            unfold.className = "strip-expand";
            unfold.textContent = "\u25be " + gettext("people");  // turned: it points left
            unfold.title = gettext("Show the people here and their cameras.");
            unfold.hidden = true;
            strip.appendChild(unfold);

            this.stripSplit = new assembly.Split($("strip-split"), {
                name: "people",
                axis: "x",
                grow: -1,
                min: 150,
                max: function () {
                    return Math.max(200, Math.round(window.innerWidth * 0.7));
                },
                initial: function () {
                    return 168;
                },
                apply: function (size, folded) {
                    page.style.setProperty("--strip-width", (folded ? 36 : size) + "px");
                    document.body.classList.toggle("strip-folded", folded);
                    unfold.hidden = !folded;
                    fold.setAttribute("aria-expanded", !folded);
                    if (_this.workSplit) {
                        _this.workSplit.refit();
                    }
                    if (_this.carets) {
                        _this.carets.renderSoon();
                    }
                }
            });
            fold.addEventListener("click", function () {
                _this.stripSplit.setFolded(true);
            });
            unfold.addEventListener("click", function () {
                _this.stripSplit.setFolded(false);
            });
        },

        setNotesFolded: function (folded, quiet) {
            var work = $("space-work");
            if (folded && this.workSplit.folded) {
                this.workSplit.setFolded(false);  // never both
            }
            work.classList.toggle("notes-folded", folded);
            if (!quiet) {
                storage("klap.space.notes-folded", folded ? "1" : null);
            }
            this.renderFolds();
        },

        renderFolds: function () {
            var work = $("space-work");
            [["docs", work.classList.contains("docs-folded")],
             ["notes", work.classList.contains("notes-folded")]].forEach(function (pair) {
                var fold = document.querySelector('[data-fold="' + pair[0] + '"]');
                if (fold) {
                    fold.textContent = fold.getAttribute(pair[1] ? "data-show" : "data-hide");
                    fold.setAttribute("aria-pressed", pair[1]);
                }
            });
        },

        // the chat for something to write or read
        showPane: function (name) {
            if (name === "chat") {
                if (this.chatSplit.folded) {
                    this.chatSplit.setFolded(false);
                }
            } else if (name === "centre") {
                if ($("space-work").classList.contains("notes-folded")) {
                    this.setNotesFolded(false);
                }
            } else if (this.workSplit.folded) {
                this.workSplit.setFolded(false);
            }
        },

        // the line on the folded chat: how many new messages, and the last
        renderChatHandle: function (folded) {
            if (folded === undefined) {
                folded = !!(this.chatSplit && this.chatSplit.folded);
            }
            var unread = folded ? this.unread || 0 : 0;
            $("chat-unread").textContent = unread
                ? interpolate(ngettext(":: %(count)s new", ":: %(count)s new", unread), {count: unread}, true)
                : "";
            var last = this.lastSeenMessage;
            $("chat-last").textContent = last && folded
                ? ":: " + (last.author || gettext("someone")) + ": " +
                  (last.text || (last.items && last.items.length ? "[" + last.items[0].title + "]" : "")).slice(0, 120)
                : "";
        },

        refreshState: function () {
            var _this = this;
            return this.get(this.urls.state).then(function (state) {
                var endedHere = _this.state.current && !state.current;
                _this.state = state;
                _this.showName(state.name, state.url);
                _this.renderState();
                if (!_this.sessionId || !_this.findSession(_this.sessionId)) {
                    _this.selectSession(state.current ||
                                        (state.sessions[0] && state.sessions[0].id) || null);
                } else if (state.current && state.current !== _this.sessionId && !_this.pinned) {
                    _this.selectSession(state.current);
                }
                if (endedHere) {
                    _this.stopTakingNotes();
                }
                _this.restoreTakingNotes();
                _this.renderSessionTools();
            }).catch(function () {});
        },

        findSession: function (id) {
            return this.state.sessions.filter(function (session) {
                return session.id === id;
            })[0];
        },

        selectSession: function (id) {
            // looking at an old session stays until the person changes it
            this.pinned = !!id && id !== this.state.current;
            $("space-centre").classList.toggle("no-session", !id);
            if (id && id === this.sessionId) {
                return;
            }
            this.sessionId = id;
            $("session-select").value = id || "";
            var session = id && this.findSession(id);
            $("note-session").textContent = session ? session.title : "";
            $("pad-history").hidden = true;
            if (id) {
                this.pad.open(id);
            } else {
                this.pad.close();
                $("pad-text").value = "";
                $("pad-text").disabled = false;  // the first touch starts a meeting
                $("pad-status").textContent = gettext("write: a meeting starts by itself");
            }
            this.renderSessionTools();
        },

        renderState: function () {
            var state = this.state, select = $("session-select"), list = $("space-categories");

            select.textContent = "";
            if (!state.sessions.length) {
                select.appendChild(el("option", null, gettext("no sessions yet")));
            }
            state.sessions.forEach(function (session) {
                var option = el("option", null, session.title + " :: " + formatTime(session.started_at) +
                                (session.ended_at ? "" : " :: " + gettext("now")));
                option.value = session.id;
                select.appendChild(option);
            });
            select.value = this.sessionId || "";

            var filter = $("library-category"), chosen = filter.value;
            filter.textContent = "";
            var all = el("option", null, gettext("all categories"));
            all.value = "";
            filter.appendChild(all);
            list.textContent = "";
            state.categories.forEach(function (name) {
                var option = el("option", null, name);
                option.value = name;
                filter.appendChild(option);
                var suggestion = el("option");
                suggestion.value = name;
                list.appendChild(suggestion);
            });
            filter.value = chosen;

            var chatCategory = $("chat-category"), chatChosen = chatCategory.value;
            chatCategory.textContent = "";
            chatCategory.appendChild(all.cloneNode(true));
            state.categories.forEach(function (name) {
                var option = el("option", null, name);
                option.value = name;
                chatCategory.appendChild(option);
            });
            chatCategory.value = chatChosen;

            $("space-usage").textContent = interpolate(gettext("%(used)s of %(max)s"), {
                used: formatSize(state.usedBytes || 0), max: formatSize(state.maxBytes || 0)
            }, true);
            this.renderMeetings();
        },

        // --------------------------------------------------------- meetings

        bindMeetings: function () {
            var _this = this;
            $("calendar-url").value = this.urls.calendar;
            $("calendar-copy").addEventListener("click", function () {
                var input = $("calendar-url");
                input.select();
                (navigator.clipboard ? navigator.clipboard.writeText(input.value) : Promise.reject())
                    .then(function () {
                        _this.notify(gettext("The address of the calendar is copied."));
                    }).catch(function () {
                        document.execCommand && document.execCommand("copy");
                    });
            });
            $("meeting-form").addEventListener("submit", function (event) {
                event.preventDefault();
                if (!_this.requireName()) {
                    return;
                }
                // the browser gives the local time; the server keeps UTC
                var start = new Date($("meeting-start").value);
                if (isNaN(start.getTime())) {
                    _this.notify(gettext("The date or the time is not valid."));
                    return;
                }
                var end = new Date(start.getTime() + Number($("meeting-length").value) * 60000);
                _this.planMeeting({
                    title: $("meeting-title").value,
                    starts_at: start.toISOString(),
                    ends_at: end.toISOString(),
                    note: $("meeting-note").value
                }).then(function () {
                    $("meeting-title").value = "";
                    $("meeting-note").value = "";
                }).catch(_this.fail.bind(_this));
            });

            // a date from the notes or the board (dates.js)
            this.dates = new assembly.DateForm({
                dialog: $("date-dialog"),
                canPlan: function () {
                    return _this.requireName();
                },
                plan: function (fields) {
                    return _this.planMeeting(fields);
                },
                notify: function (text) {
                    _this.notify(text);
                },
                planned: function (meeting, line) {
                    if (_this.sessionId && _this.pad.text) {
                        _this.pad.insertLine(line);
                    }
                    if (_this.dateFrom === "board") {
                        _this.board.addNoteCard(line);
                    }
                }
            });
        },

        // a planned meeting of the space; resolves with the meeting
        planMeeting: function (fields) {
            var _this = this;
            return this.post(this.urls.meetingNew, fields).then(function (data) {
                _this.announce("state");
                _this.refreshState();
                return data.meeting;
            });
        },

        openDate: function (from, title) {
            this.dateFrom = from;
            this.dates.open(title);
        },

        // the first planned meeting that can start now, and has no session
        dueMeeting: function () {
            var soon = Date.now() + 60 * 60 * 1000;
            return (this.state.meetings || []).filter(function (meeting) {
                // a meeting with a space of its own starts there, not here
                return !meeting.session && !meeting.branch &&
                    new Date(meeting.starts_at).getTime() <= soon &&
                    new Date(meeting.ends_at).getTime() >= Date.now();
            })[0] || null;
        },

        renderMeetings: function () {
            var _this = this, list = $("meeting-list"),
                meetings = this.state.meetings || [], current = this.state.current,
                due = this.dueMeeting();
            list.textContent = "";
            $("meetings-count").textContent = meetings.length ? "(" + meetings.length + ")" : "";
            if (!meetings.length) {
                list.appendChild(el("li", "doc-meta", gettext("No meeting is planned.")));
            }
            meetings.forEach(function (meeting) {
                var start = new Date(meeting.starts_at), end = new Date(meeting.ends_at),
                    row = el("li", "meeting");
                row.appendChild(el("strong", null, meeting.title));
                row.appendChild(document.createTextNode(" :: " + start.toLocaleDateString([], {
                    weekday: "short", day: "numeric", month: "short"}) + " " +
                    start.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) + "–" +
                    end.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) + " :: "));
                var google = el("a", null, gettext("Google Calendar"));
                google.href = meeting.google;
                google.target = "_blank";
                google.rel = "noopener noreferrer";
                google.title = gettext("Opens Google Calendar with this meeting filled in. Save it there.");
                row.appendChild(google);
                row.appendChild(document.createTextNode(" "));
                var ics = el("a", null, ".ics");
                ics.href = meeting.ics;
                ics.title = gettext("For other calendars: Apple, Outlook, Thunderbird…");
                row.appendChild(ics);
                if (meeting.branch) {
                    row.appendChild(document.createTextNode(" :: "));
                    var open = el("a", "meeting-branch", gettext("open its space") + " →");
                    open.href = meeting.branch.url;
                    open.title = meeting.branch.name;
                    row.appendChild(open);
                }
                if (meeting.session) {
                    row.appendChild(document.createTextNode(" :: " + gettext("held")));
                } else {
                    if (due && due.id === meeting.id && !current) {
                        row.appendChild(document.createTextNode(" "));
                        row.appendChild(button("", gettext("start it now"), function () {
                            _this.startSession(meeting);
                        }));
                    }
                    row.appendChild(document.createTextNode(" "));
                    row.appendChild(button("link", gettext("take off"), function () {
                        if (!window.confirm(gettext("Take this meeting off the plan? Calendars that follow this space lose it too."))) {
                            return;
                        }
                        _this.post(_this.urlFor("meetingRemove", meeting.id)).then(function () {
                            _this.announce("state");
                            return _this.refreshState();
                        }).catch(_this.fail.bind(_this));
                    }));
                }
                if (meeting.note) {
                    row.appendChild(el("div", "doc-meta", meeting.note));
                }
                list.appendChild(row);
            });
            if (!$("meeting-start").value) {
                // tomorrow at 18:00, in the time of this computer
                var next = new Date();
                next.setDate(next.getDate() + 1);
                next.setHours(18, 0, 0, 0);
                var pad = function (n) { return (n < 10 ? "0" : "") + n; };
                $("meeting-start").value = next.getFullYear() + "-" + pad(next.getMonth() + 1) + "-" +
                    pad(next.getDate()) + "T18:00";
            }
            // the button to start says which meeting it starts
            $("session-title").placeholder = due && !current
                ? interpolate(gettext("or start: %(title)s"), {title: due.title}, true)
                : gettext("title of a new session");
        },

        renderSessionTools: function () {
            var current = this.state.current;
            $("session-start-tools").hidden = !!current;
            $("session-end").hidden = !current;
            var selected = !!this.sessionId;
            $("session-export").hidden = !selected;
            $("session-zip").hidden = !selected;
            $("session-print").hidden = !selected;
            $("session-log").hidden = !selected;
            if (selected) {
                $("session-export").href = this.urlFor("sessionExport", this.sessionId);
                $("session-zip").href = this.urlFor("sessionZip", this.sessionId);
                $("session-print").href = this.urlFor("sessionPrint", this.sessionId);
                $("session-log").href = this.urls.log + "?session=" + this.sessionId;
            }
            $("notes-toggle").disabled = !current;
            $("notes-toggle").textContent = this.takingNotes
                ? gettext("I stopped taking notes") : gettext("I'm taking notes");
            $("notes-toggle").setAttribute("aria-pressed", this.takingNotes);
            $("notes-need-session").hidden = !!current;
            $("summary-import").disabled = !selected;
        },

        // ------------------------------------------------------------- cards

        // a document, in the chat and in the library
        card: function (item) {
            var _this = this, card = el("div", "doc-card");
            card.setAttribute("data-kind", item.kind);

            if (item.file && item.mime.indexOf("image/") === 0) {
                var preview = el("img", "doc-preview");
                preview.loading = "lazy";
                preview.alt = item.title;
                preview.src = item.file;
                preview.addEventListener("click", function () {
                    _this.openItem(item.id);
                });
                card.appendChild(preview);
            }

            var title = el("div", "doc-title");
            title.appendChild(el("span", "doc-kind", "[" + this.kindLabel(item.kind) + "]"));
            title.appendChild(document.createTextNode(" "));
            title.appendChild(button("doc-open link", item.title, function () {
                _this.openItem(item.id);
            }));
            card.appendChild(title);

            var details = [];
            if (item.size) {
                details.push(formatSize(item.size));
            }
            if (item.url) {
                details.push(item.url);
            }
            details.push(item.author || gettext("someone"));
            card.appendChild(el("div", "doc-meta", details.join(" :: ")));

            card.appendChild(this.categoryLine(item));
            return card;
        },

        // Each document that this person adds to the open session gets a
        // line in its notes. Only the browser that added it writes the
        // line, so it is there once; the others get it with the notes.
        linkInNotes: function (items) {
            var current = this.state.current, _this = this;
            if (!current || !items || this.sessionId !== current) {
                return;
            }
            items.forEach(function (item) {
                if (item && (item.session === current || item.session === undefined ||
                             item.kind === "url")) {
                    _this.pad.appendLine(current, _this.docLink(item));
                }
            });
        },

        // the line of a document in the notes: Markdown, and the export
        // turns "#doc-ID" into the file or the address
        docLink: function (item) {
            var title = String(item.title || "").replace(/[\[\]]/g, "");
            return "- [" + title + "](#doc-" + item.id + ")\n";
        },

        kindLabel: function (kind) {
            var found = this.config.kinds.filter(function (entry) {
                return entry.kind === kind;
            })[0];
            return found ? found.label : kind;
        },

        categoryLine: function (item) {
            var _this = this, line = el("div", "doc-categories");

            item.categories.forEach(function (name) {
                line.appendChild(button("chip is-set", name, function () {
                    _this.setCategories(item, item.categories.filter(function (other) {
                        return other !== name;
                    }));
                }));
            });
            item.suggested.filter(function (name) {
                return item.categories.indexOf(name) === -1;
            }).forEach(function (name) {
                var chip = button("chip is-suggested", "+ " + name, function () {
                    _this.setCategories(item, item.categories.concat([name]));
                });
                chip.title = gettext("suggested category");
                line.appendChild(chip);
            });

            var add = button("chip", gettext("+ category"), function () {
                var input = el("input", "chip-input");
                input.setAttribute("list", "space-categories");
                input.maxLength = 40;
                input.setAttribute("aria-label", gettext("category"));
                input.addEventListener("keydown", function (event) {
                    if (event.key === "Enter" && input.value.trim()) {
                        _this.setCategories(item, item.categories.concat([input.value.trim()]));
                    } else if (event.key === "Escape") {
                        input.replaceWith(add);
                    }
                });
                add.replaceWith(input);
                input.focus();
            });
            line.appendChild(add);
            return line;
        },

        setCategories: function (item, names) {
            var _this = this;
            this.post(this.urlFor("item", item.id), {categories: names}).then(function () {
                _this.announce("library");
                _this.loadLibrary();
                _this.loadChat(true);
                _this.refreshState();
                if (_this.openedItem === item.id) {
                    _this.openItem(item.id, true);
                }
            }).catch(this.fail.bind(this));
        },

        // -------------------------------------------------------------- name

        // a new guest gives a name first; then the chat opens
        bindName: function () {
            var _this = this;
            $("name-form").addEventListener("submit", function (event) {
                event.preventDefault();
                var name = $("name-input").value.trim();
                if (!name) {
                    $("name-input").focus();
                    return;
                }
                _this.presence.setName(name);
                _this.setName(name);
                $("chat-input").focus();
            });
            // the same question changes a name later
            $("name-change").addEventListener("click", function () {
                _this.renaming = true;
                _this.renderName();
                $("name-input").value = _this.name;
                $("name-input").select();
            });
            $("name-cancel").addEventListener("click", function () {
                _this.renaming = false;
                _this.renderName();
            });
            this.renderName();
        },

        renderName: function () {
            var asking = !this.named || !!this.renaming;
            $("name-form").hidden = !asking;
            $("chat-form").hidden = asking;
            $("name-cancel").hidden = !this.named;
            $("chat-as").textContent = interpolate(
                gettext("you write as %(name)s ::"), {name: this.name}, true);
        },

        setName: function (name) {
            this.name = name;
            this.named = true;
            this.renaming = false;
            this.chatError(null);
            this.renderName();
            // kept for the next visit
            this.post(this.urls.name, {name: name}).catch(function () {});
        },

        // false, and the question for the name, when the person has no name yet
        requireName: function () {
            if (this.named) {
                return true;
            }
            this.showPane("chat");
            this.chatError(gettext("Write your name first. Then you can write, send files and start sessions."));
            $("name-input").focus();
            return false;
        },

        chatError: function (text) {
            var line = $("chat-error");
            line.textContent = text || "";
            line.hidden = !text;
        },

        // -------------------------------------------------------------- chat

        bindChat: function () {
            var _this = this, input = $("chat-input"), pane = $("chat-pane");

            $("chat-form").addEventListener("submit", function (event) {
                event.preventDefault();
                _this.sendMessage();
            });
            input.addEventListener("keydown", function (event) {
                if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
                    event.preventDefault();
                    _this.sendMessage();
                }
            });
            $("chat-attach").addEventListener("click", function () {
                $("chat-file").click();
            });
            $("chat-file").addEventListener("change", function (event) {
                _this.addUploads(event.target.files, {chat: true});
                event.target.value = "";
            });
            ["chat-search", "chat-kind", "chat-category", "chat-person"].forEach(function (id) {
                $(id).addEventListener("change", function () {
                    _this.loadChat(true);
                });
            });

            this.dropZone(pane, {chat: true});

            // a screenshot pasted anywhere on the page goes to the chat
            document.addEventListener("paste", function (event) {
                var files = event.clipboardData && event.clipboardData.files;
                if (files && files.length) {
                    event.preventDefault();
                    _this.showPane("chat");
                    _this.addUploads(files, {chat: true, pasted: true});
                }
            });
        },

        dropZone: function (zone, options) {
            var _this = this, depth = 0;
            zone.addEventListener("dragenter", function (event) {
                if (hasFiles(event)) {
                    event.preventDefault();
                    depth++;
                    zone.classList.add("is-dropping");
                }
            });
            zone.addEventListener("dragover", function (event) {
                if (hasFiles(event)) {
                    event.preventDefault();
                }
            });
            zone.addEventListener("dragleave", function () {
                depth = Math.max(0, depth - 1);
                if (!depth) {
                    zone.classList.remove("is-dropping");
                }
            });
            zone.addEventListener("drop", function (event) {
                if (hasFiles(event)) {
                    event.preventDefault();
                    depth = 0;
                    zone.classList.remove("is-dropping");
                    _this.addUploads(event.dataTransfer.files, options);
                }
            });
        },

        chatFiltered: function () {
            return ["chat-search", "chat-kind", "chat-category", "chat-person"].some(function (id) {
                return $(id).value;
            });
        },

        chatQuery: function () {
            var parts = [];
            [["q", "chat-search"], ["kind", "chat-kind"], ["category", "chat-category"],
             ["person", "chat-person"]].forEach(function (pair) {
                if ($(pair[1]).value) {
                    parts.push(pair[0] + "=" + encodeURIComponent($(pair[1]).value));
                }
            });
            return parts;
        },

        loadChat: function (whole) {
            var _this = this, query = this.chatQuery();
            if (this.chatFiltered()) {
                whole = true;
            }
            if (!whole) {
                query.push("after=" + this.lastMessage);
            }
            var serial = this.chatSerial = (this.chatSerial || 0) + 1;
            return this.get(this.urls.chat + (query.length ? "?" + query.join("&") : ""))
                .then(function (data) {
                    if (serial === _this.chatSerial) {
                        _this.renderChat(data.messages, whole);
                    }
                }).catch(function () {});
        },

        renderChat: function (messages, whole) {
            var list = $("chat-messages"),
                stay = list.scrollHeight - list.scrollTop - list.clientHeight < NEAR_BOTTOM,
                scroll = list.scrollTop;

            if (whole) {
                list.textContent = "";
                this.lastMessage = 0;
            }
            var empty = list.querySelector(".space-empty"),
                sending = list.querySelector(".is-sending");
            if (empty && messages.length) {
                empty.remove();
            }
            messages.forEach(function (message) {
                if (!list.querySelector('[data-message="' + message.id + '"]')) {
                    // a message on its way stays the last one
                    list.insertBefore(this.messageElement(message), sending);
                    if (!whole && message.id > this.lastMessage &&
                            message.author !== this.name) {
                        this.unread = (this.unread || 0) + 1;
                    }
                }
                this.lastMessage = Math.max(this.lastMessage, message.id);
                if (!this.chatFiltered() && (!this.lastSeenMessage || message.id >= this.lastSeenMessage.id)) {
                    this.lastSeenMessage = message;
                }
                this.rememberPerson(message.author);
            }, this);
            this.renderChatHandle();
            if (!list.firstChild) {
                list.appendChild(el("p", "space-empty", this.chatFiltered()
                    ? gettext("No message matches.")
                    : gettext("No messages yet. Write the first one below.")));
            }
            list.scrollTop = stay ? list.scrollHeight : scroll;
        },

        rememberPerson: function (name) {
            var select = $("chat-person");
            if (name && !Array.prototype.some.call(select.options, function (option) {
                return option.value === name;
            })) {
                var option = el("option", null, name);
                option.value = name;
                select.appendChild(option);
            }
        },

        messageElement: function (message) {
            var row = el("div", "chat-message");
            row.setAttribute("data-message", message.id);
            var head = el("div", "chat-head");
            head.appendChild(el("strong", null, message.author || gettext("someone")));
            head.appendChild(el("span", "chat-time",
                                message.note || formatTime(message.created_at)));
            row.appendChild(head);
            if (message.text) {
                row.appendChild(el("div", "chat-text", message.text));
            }
            message.items.forEach(function (item) {
                row.appendChild(this.card(item));
            }, this);
            return row;
        },

        sendMessage: function () {
            var _this = this, input = $("chat-input"), text = input.value.trim(),
                list = $("chat-messages");
            if (!text) {
                input.focus();
                return;
            }
            if (!this.requireName()) {
                return;
            }
            input.value = "";
            this.chatError(null);

            // the message shows at once, in grey until the server has it
            var empty = list.querySelector(".space-empty");
            if (empty) {
                empty.remove();
            }
            var pending = this.messageElement({
                id: "sending", author: this.name, text: text, items: [],
                note: gettext("sending…")
            });
            pending.classList.add("is-sending");
            list.appendChild(pending);
            list.scrollTop = list.scrollHeight;

            this.post(this.urls.chatPost, {text: text, session: this.state.current})
                .then(function (data) {
                    pending.remove();
                    _this.renderChat([data.message], false);
                    list.scrollTop = list.scrollHeight;
                    _this.announce(data.message.items.length ? "library" : "chat");
                    if (data.message.items.length) {
                        _this.loadLibrary();
                        _this.linkInNotes(data.message.items);
                    }
                })
                .catch(function (error) {
                    pending.remove();
                    _this.renderChat([], false);
                    // the words come back, unless the person already writes again
                    input.value = input.value ? text + "\n" + input.value : text;
                    _this.chatError(interpolate(
                        gettext("The message was not sent: %(error)s Your text is still here."),
                        {error: error.message}, true));
                    input.focus();
                });
        },

        // ----------------------------------------------------------- uploads

        addUploads: function (files, options) {
            if (!this.requireName()) {
                return;
            }
            Array.prototype.forEach.call(files, function (file) {
                var upload = {file: file, options: options, row: el("div", "upload-row")};
                upload.label = el("span", "upload-name", file.name || gettext("pasted image"));
                upload.bar = el("progress", "upload-bar");
                upload.bar.max = 100;
                upload.bar.value = 0;
                upload.cancel = button("link", gettext("cancel"), this.cancelUpload.bind(this, upload));
                upload.row.appendChild(upload.label);
                upload.row.appendChild(upload.bar);
                upload.row.appendChild(upload.cancel);
                $("chat-uploads").appendChild(upload.row);

                if (file.size > this.config.maxFileBytes) {
                    this.uploadFailed(upload, interpolate(gettext("too big :: the limit is %(max)s"),
                                                          {max: formatSize(this.config.maxFileBytes)}, true));
                } else {
                    this.uploads.push(upload);
                }
            }, this);
            this.nextUpload();
        },

        cancelUpload: function (upload) {
            this.uploads = this.uploads.filter(function (other) {
                return other !== upload;
            });
            if (upload.xhr) {
                upload.xhr.abort();
            }
            upload.row.remove();
        },

        uploadFailed: function (upload, message) {
            upload.row.classList.add("is-error");
            upload.bar.remove();
            upload.row.insertBefore(el("span", "upload-error", message), upload.cancel);
            upload.cancel.textContent = gettext("close");
        },

        nextUpload: function () {
            while (this.activeUploads < MAX_UPLOADS && this.uploads.length) {
                this.send(this.uploads.shift());
            }
        },

        send: function (upload) {
            var _this = this, xhr = upload.xhr = new XMLHttpRequest(), form = new FormData(),
                options = upload.options, file = upload.file;

            this.activeUploads++;
            var filename = file.name;
            if (options.pasted && (!filename || filename === "image.png")) {
                filename = "screenshot-" + new Date().toISOString().replace(/[:.]/g, "-") + ".png";
            }
            form.append("file", file, filename);
            form.append("name", this.name);
            if (this.state.current) {
                form.append("session", this.state.current);
            }
            if (options.chat) {
                form.append("chat", "1");
            }
            if (options.pasted) {
                form.append("pasted", "1");
            }

            function finished() {
                upload.xhr = null;
                _this.activeUploads--;
                _this.nextUpload();
            }

            xhr.open("POST", this.urls.upload);
            xhr.setRequestHeader("X-CSRFToken", this.config.csrfToken);
            xhr.upload.onprogress = function (event) {
                if (event.lengthComputable) {
                    upload.bar.value = 100 * event.loaded / event.total;
                }
            };
            xhr.onload = function () {
                var data = {};
                try {
                    data = JSON.parse(xhr.responseText);
                } catch (e) {
                    data = {};
                }
                if (xhr.status >= 200 && xhr.status < 300) {
                    upload.row.remove();
                    if (data.message) {
                        _this.renderChat([data.message], false);
                    }
                    _this.linkInNotes([data.item]);
                    _this.announce("library");
                    _this.loadLibrary();
                    _this.refreshState();
                } else if (xhr.status === 413 && !data.error) {
                    _this.uploadFailed(upload, gettext("The file is too big."));
                } else {
                    _this.uploadFailed(upload, data.error || gettext("That did not work. Try again."));
                }
                finished();
            };
            xhr.onerror = function () {
                _this.uploadFailed(upload, gettext("The connection failed."));
                finished();
            };
            xhr.onabort = finished;
            xhr.send(form);
        },

        // ----------------------------------------------------------- library

        bindLibrary: function () {
            var _this = this;

            // who keeps the space also sees what was removed, to bring it back
            if (this.config.canManage) {
                var removed = el("label", "doc-removed-filter"), box = el("input");
                box.type = "checkbox";
                box.id = "library-removed";
                removed.appendChild(box);
                removed.appendChild(document.createTextNode(" " + gettext("removed documents")));
                removed.title = gettext("Documents that someone removed. You can bring them back.");
                document.querySelector(".doc-tools .filters").appendChild(removed);
                box.addEventListener("change", function () {
                    _this.loadLibrary();
                });
            }
            this.renderGroup();

            ["library-search", "library-kind", "library-category", "library-session"].forEach(function (id) {
                $(id).addEventListener("change", _this.loadLibrary.bind(_this));
            });
            this.dropZone($("library-pane"), {});
            $("library-attach").addEventListener("click", function () {
                $("library-file").click();
            });
            $("library-file").addEventListener("change", function (event) {
                _this.addUploads(event.target.files, {});
                event.target.value = "";
            });
            $("library-add-form").addEventListener("submit", function (event) {
                event.preventDefault();
                if (!_this.requireName()) {
                    return;
                }
                var value = $("library-add-text").value.trim(),
                    title = $("library-add-title").value.trim(),
                    isLink = /^https?:\/\//i.test(value),
                    data = isLink ? {url: value, title: title} : {body: value, title: title};
                data.session = _this.state.current;
                _this.post(_this.urls.itemNew, data).then(function (result) {
                    _this.linkInNotes([result.item]);
                    $("library-add-text").value = "";
                    $("library-add-title").value = "";
                    _this.announce("library");
                    _this.loadLibrary();
                }).catch(_this.fail.bind(_this));
            });
        },

        loadLibrary: function () {
            var _this = this, parts = [];
            [["q", "library-search"], ["kind", "library-kind"], ["category", "library-category"]]
                .forEach(function (pair) {
                    if ($(pair[1]).value) {
                        parts.push(pair[0] + "=" + encodeURIComponent($(pair[1]).value));
                    }
                });
            if ($("library-session").checked && this.sessionId) {
                parts.push("session=" + this.sessionId);
            }
            if ($("library-removed") && $("library-removed").checked) {
                parts.push("removed=1");
            }
            var serial = this.librarySerial = (this.librarySerial || 0) + 1;
            return this.get(this.urls.items + (parts.length ? "?" + parts.join("&") : ""))
                .then(function (data) {
                    if (serial === _this.librarySerial) {
                        _this.renderLibrary(data.items);
                    }
                }).catch(function () {});
        },

        // Each document is a node, like a reason on the claim map: its line
        // says what it does for the notes (because, but, however...). The
        // list is updated in place, so an open document stays open and a
        // PDF does not load again when someone else adds something.
        renderLibrary: function (items) {
            var list = $("library-items"), nodes = {};
            this.libraryItems = items;
            items.forEach(function (item) {
                this.itemCache[item.id] = item;
            }, this);
            this.board.renderSoon();
            this.updateMoves();
            Array.prototype.forEach.call(list.querySelectorAll(":scope > .doc-node"), function (node) {
                nodes[node.getAttribute("data-item")] = node;
            });
            var empty = list.querySelector(":scope > .space-empty");
            if (empty) {
                empty.remove();
            }
            items.forEach(function (item, index) {
                var key = JSON.stringify(item), node = nodes[item.id];
                delete nodes[item.id];
                if (!node || node.getAttribute("data-key") !== key) {
                    var fresh = this.docNode(item);
                    if (node) {
                        var body = node.querySelector(":scope > .doc-body");
                        if (body) {
                            fresh.appendChild(body);
                            fresh.classList.add("is-open");
                        }
                        node.replaceWith(fresh);
                    }
                    node = fresh;
                }
                if (list.children[index] !== node) {
                    list.insertBefore(node, list.children[index] || null);
                }
            }, this);
            Object.keys(nodes).forEach(function (id) {
                // an open document that the filter hides stays in view
                if (Number(id) === this.openedItem) {
                    list.appendChild(nodes[id]);
                } else {
                    nodes[id].remove();
                }
            }, this);
            if (!items.length && !list.children.length) {
                list.appendChild(el("p", "space-empty",
                    gettext("Nothing here yet. Drop files here or in the chat. Each document gets a line in the notes.")));
            }
        },

        sessionDocs: function () {
            var id = this.sessionId;
            return (this.libraryItems || []).filter(function (item) {
                return id && item.session === id && !item.removed;
            });
        },

        // the centre pane shows the notes or the board of the session
        bindCentre: function () {
            var _this = this, kept = null;
            Array.prototype.forEach.call(document.querySelectorAll(".centre-view"), function (button) {
                button.addEventListener("click", function () {
                    _this.showBoard(button.getAttribute("data-centre") === "board");
                });
            });
            // the selected words of the notes, for "+ card" on the board
            $("pad-text").addEventListener("blur", function () {
                var textarea = this;
                _this.notesSelection = textarea.value.slice(textarea.selectionStart, textarea.selectionEnd);
            });
            try {
                kept = localStorage.getItem("klap.space.centre");
            } catch (e) {}
            this.showBoard(kept === "board", true);
        },

        showBoard: function (on, quiet) {
            $("space-centre").classList.toggle("show-board", on);
            Array.prototype.forEach.call(document.querySelectorAll(".centre-view"), function (button) {
                button.setAttribute("aria-pressed", (button.getAttribute("data-centre") === "board") === on);
            });
            this.board.show(on);
            if (on && !quiet) {
                this.showPane("centre");
                // a phone has no room for the board and the chat together
                if (window.matchMedia && window.matchMedia("(max-width: 860px)").matches &&
                    !this.chatSplit.folded) {
                    this.chatSplit.setFolded(true);
                }
                $("board").focus({preventScroll: true});
            }
            try {
                localStorage.setItem("klap.space.centre", on ? "board" : "notes");
            } catch (e) {}
        },

        // the next step in the notes (moves.js), from what is there now
        updateMoves: function () {
            if (!this.moves) {
                return;
            }
            var id = this.sessionId, session = id && this.findSession(id),
                pad = this.pad;
            if (!session || !pad.text || pad.loading) {
                this.moves.update(null);
                return;
            }
            this.moves.update({
                session: id,
                text: this.outline ? this.outline.renderText() : pad.text.toString(),
                docs: this.sessionDocs(),
                minutes: (Date.now() - new Date(session.started_at).getTime()) / 60000,
                boardEmpty: this.board ? this.board.isEmpty() : true,
                notHeard: this.together ? this.together.notHeard() : []
            });
        },

        relationOf: function (name) {
            return this.config.relations.filter(function (relation) {
                return relation["class"] === name;
            })[0];
        },

        docNode: function (item) {
            var _this = this, relation = this.relationOf(item.relation),
                node = el("div", "doc-node t-" + (relation ? relation["class"] : "source") +
                          (item.removed ? " is-removed" : ""));
            node.setAttribute("data-item", item.id);
            node.setAttribute("data-key", JSON.stringify(item));
            // drag it onto the board
            node.draggable = !item.removed;
            node.addEventListener("dragstart", function (event) {
                if (event.target !== node) {
                    return;
                }
                event.dataTransfer.setData("application/x-klap-item", String(item.id));
                event.dataTransfer.setData("text/plain", item.title);
                event.dataTransfer.effectAllowed = "copy";
            });
            var label = el("button", "doc-rel link", relation ? relation.label : gettext("source"));
            label.type = "button";
            label.title = relation ? relation.help : gettext("What does this document do for the notes? Open it to choose.");
            label.addEventListener("click", function () {
                _this.openItem(item.id);
            });
            node.appendChild(label);
            node.appendChild(this.card(item));
            return node;
        },

        // ---------------------------------------------------------- document

        // opens a document in its node, in place; one at a time
        openItem: function (id) {
            var _this = this;
            return this.get(this.urlFor("item", id)).then(function (data) {
                var list = $("library-items"),
                    node = list.querySelector('.doc-node[data-item="' + id + '"]');
                if (!node) {
                    // not in the list (a filter, or only in the chat)
                    node = _this.docNode(data.item);
                    list.insertBefore(node, list.firstChild);
                    var empty = list.querySelector(":scope > .space-empty");
                    if (empty) {
                        empty.remove();
                    }
                }
                if (_this.openedItem && _this.openedItem !== id) {
                    _this.closeItem();
                }
                var body = node.querySelector(":scope > .doc-body");
                if (!body) {
                    body = el("div", "doc-body");
                    node.appendChild(body);
                }
                _this.openedItem = id;
                node.classList.add("is-open");
                _this.renderItem(data, body);
                _this.showPane("documents");
                if ($("space-work").classList.contains("notes-folded") === false &&
                        window.matchMedia && window.matchMedia("(max-width: 860px)").matches) {
                    node.scrollIntoView({block: "start", behavior: "smooth"});
                } else {
                    node.scrollIntoView({block: "nearest"});
                }
            }).catch(this.fail.bind(this));
        },

        closeItem: function () {
            var node = this.openedItem &&
                $("library-items").querySelector('.doc-node[data-item="' + this.openedItem + '"]');
            if (node) {
                node.classList.remove("is-open");
                var body = node.querySelector(":scope > .doc-body");
                if (body) {
                    body.remove();
                }
            }
            this.openedItem = null;
        },

        // what a document does for the notes: the reason types of the claim
        relationPicker: function (item) {
            var _this = this, row = el("div", "instruments doc-relations");
            row.setAttribute("role", "group");
            row.setAttribute("aria-label", gettext("what this document does for the notes"));
            [{"class": "", label: gettext("source"), help: gettext("only a source, no reason")}]
                .concat(this.config.relations).forEach(function (relation) {
                    var choice = button("instrument t-" + (relation["class"] || "source"), relation.label, function () {
                        _this.post(_this.urlFor("item", item.id), {relation: relation["class"]})
                            .then(function () {
                                _this.announce("library");
                                _this.loadLibrary();
                            }).catch(_this.fail.bind(_this));
                    });
                    choice.title = relation.help;
                    choice.setAttribute("aria-pressed", (item.relation || "") === relation["class"]);
                    row.appendChild(choice);
                });
            return row;
        },

        renderItem: function (data, view) {
            var _this = this, item = data.item;
            view.textContent = "";

            var head = el("div", "document-head");
            head.appendChild(el("h3", null, item.title));
            head.appendChild(el("p", "doc-meta",
                [this.kindLabel(item.kind), item.author || gettext("someone"),
                 formatTime(item.created_at)].join(" :: ")));
            view.appendChild(head);

            if (item.removed) {
                var gone = el("p", "space-notice", gettext("This document was removed. Only who keeps the space sees it."));
                gone.appendChild(document.createTextNode(" "));
                gone.appendChild(button("", gettext("bring it back"), function () {
                    _this.post(_this.urlFor("itemRestore", item.id)).then(function () {
                        _this.announce("library");
                        _this.notify(gettext("The document is back for everyone."));
                        _this.loadLibrary();
                        _this.openItem(item.id);
                    }).catch(_this.fail.bind(_this));
                }));
                view.appendChild(gone);
            } else {
                view.appendChild(this.relationPicker(item));
            }

            var actions = el("div", "document-actions");
            actions.appendChild(button("link", gettext("close"), function () {
                _this.closeItem();
            }));
            actions.appendChild(button("link", gettext("show to everyone"), function () {
                _this.shown = item.id;
                _this.room.broadcast("show", {item: item.id});
                _this.notify(gettext("Everyone in this space now sees this document."));
            }));
            actions.appendChild(button("link", gettext("cite in notes"), function () {
                _this.pad.insertAtCaret(_this.docLink(item));
                $("pad-text").focus();
            }));
            if (this.sessionId && item.session !== this.sessionId) {
                actions.appendChild(button("link", gettext("add to this session"), function () {
                    _this.post(_this.urlFor("itemSession", item.id), {session: _this.sessionId})
                        .then(function () {
                            _this.announce("library");
                            _this.openItem(item.id);
                            _this.loadLibrary();
                        }).catch(_this.fail.bind(_this));
                }));
            }
            if (item.file) {
                var download = el("a", null, gettext("download"));
                download.href = item.file + "?download=1";
                actions.appendChild(download);
            }
            if (data.canRemove) {
                actions.appendChild(button("link", gettext("remove"), function () {
                    if (!window.confirm(gettext("Remove this document from the space?"))) {
                        return;
                    }
                    _this.post(_this.urlFor("itemRemove", item.id)).then(function () {
                        _this.announce("library");
                        _this.closeItem();
                        _this.loadLibrary();
                        _this.loadChat(true);
                    }).catch(_this.fail.bind(_this));
                }));
            }
            view.appendChild(actions);
            view.appendChild(this.categoryLine(item));

            var content = el("div", "document-content");
            if (item.url) {
                var link = el("a", "document-link", item.url);
                link.href = item.url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                content.appendChild(link);
            } else if (item.file && item.mime.indexOf("image/") === 0) {
                var image = el("img", "document-image");
                image.alt = item.title;
                image.src = item.file;
                content.appendChild(image);
            } else if (item.mime === "application/pdf") {
                // the viewer of the browser; it does not open in a sandboxed frame
                var frame = el("iframe", "document-frame");
                frame.title = item.title;
                frame.src = item.file;
                content.appendChild(frame);
            } else if (item.file) {
                content.appendChild(el("p", "space-empty",
                    gettext("KLAP does not show this type of file. Download it to read it.")));
            } else {
                var rendered = el("div", "document-text");
                rendered.innerHTML = item.html;  // made safe by render_markdown
                content.appendChild(rendered);
            }
            view.appendChild(content);

            if (item.editable) {
                view.appendChild(this.itemEditor(item));
            }
            view.appendChild(this.itemHistory(data.history));
        },

        itemEditor: function (item) {
            var _this = this, details = el("details", "document-edit");
            details.appendChild(el("summary", null, gettext("edit")));
            var title = el("input");
            title.value = item.title;
            title.maxLength = 255;
            title.setAttribute("aria-label", gettext("title"));
            var body = el("textarea");
            body.value = item.body;
            body.rows = 12;
            body.setAttribute("aria-label", gettext("text"));
            details.appendChild(title);
            details.appendChild(body);
            details.appendChild(button("", gettext("save"), function () {
                _this.post(_this.urlFor("item", item.id), {title: title.value, body: body.value})
                    .then(function () {
                        _this.announce("library");
                        _this.openItem(item.id);
                        _this.loadLibrary();
                    }).catch(_this.fail.bind(_this));
            }));
            this.itemEditorBody = body;
            return details;
        },

        itemHistory: function (history) {
            var details = el("details", "document-history");
            details.appendChild(el("summary", null,
                interpolate(gettext("history (%(count)s)"), {count: history.length}, true)));
            history.forEach(function (revision) {
                var row = el("details", "revision");
                row.appendChild(el("summary", null, formatTime(revision.created_at) + " :: " +
                                   (revision.author || gettext("someone"))));
                row.appendChild(el("p", "doc-meta", revision.title +
                                   (revision.categories.length ? " :: " + revision.categories.join(", ") : "")));
                if (revision.body) {
                    row.appendChild(el("pre", "revision-text", revision.body));
                }
                details.appendChild(row);
            });
            return details;
        },

        // -------------------------------------------------------- pad history

        bindPadHistory: function () {
            var _this = this, panel = $("pad-history"), slider = $("pad-slider");

            $("pad-history-toggle").addEventListener("click", function () {
                if (!panel.hidden) {
                    panel.hidden = true;
                    return;
                }
                if (!_this.sessionId) {
                    return;
                }
                _this.get(_this.urlFor("padRevisions", _this.sessionId)).then(function (data) {
                    // oldest on the left
                    _this.revisions = data.revisions.reverse();
                    panel.hidden = false;
                    slider.max = Math.max(_this.revisions.length - 1, 0);
                    slider.value = slider.max;
                    _this.showRevision();
                }).catch(_this.fail.bind(_this));
            });
            slider.addEventListener("input", this.showRevision.bind(this));
            $("pad-restore").addEventListener("click", function () {
                if (_this.revisionText !== undefined &&
                        window.confirm(gettext("Bring this version back? It becomes a new edit for everyone."))) {
                    // every text of the notes, as it was (the reasons have
                    // their own history)
                    var slots = _this.revisionSlots || {notes: _this.revisionText};
                    _this.pad.slotNames().forEach(function (name) {
                        if (!(name in slots)) {
                            slots[name] = "";
                        }
                    });
                    Object.keys(slots).forEach(function (name) {
                        _this.pad.replaceSlot(name, slots[name]);
                    });
                    panel.hidden = true;
                }
            });
        },

        showRevision: function () {
            var _this = this, revision = this.revisions[Number($("pad-slider").value)];
            $("pad-restore").disabled = !revision;
            if (!revision) {
                $("pad-revision-time").textContent = gettext("no saved versions yet");
                $("pad-revision-text").textContent = "";
                this.revisionText = undefined;
                return;
            }
            $("pad-revision-time").textContent = formatTime(revision.created_at);
            this.get(this.urlFor("padRevisions", this.sessionId) + "/" + revision.id)
                .then(function (data) {
                    _this.revisionText = data.text;
                    _this.revisionSlots = data.slots || null;
                    $("pad-revision-text").textContent = data.text;
                }).catch(this.fail.bind(this));
        },

        // ------------------------------------------- meeting summaries (Muesli)

        isTakingNotes: function (id) {
            return id === "me" ? this.takingNotes : !!this.noteTakers[id];
        },

        updateNoteTakers: function () {
            var _this = this,
                names = Object.keys(this.noteTakers).map(function (id) {
                    return _this.presence.name(id) || gettext("someone");
                });
            if (this.takingNotes) {
                names.unshift(gettext("you"));
            }
            var banner = $("notes-banner");
            banner.hidden = !names.length;
            banner.textContent = names.length ? interpolate(
                gettext("recording notes on their computer :: %(names)s"),
                {names: names.join(", ")}, true) : "";
            Object.keys(this.presence.tiles).forEach(this.presence.updateTile, this.presence);
        },

        setTakingNotes: function (on) {
            var current = this.state.current;
            if (on && !current) {
                return;
            }
            this.takingNotes = on;
            this.notesSession = on ? current : null;
            storage("klap.space.notes." + this.config.room, on ? String(current) : null);
            this.room.broadcast("taking-notes", {on: on});
            this.updateNoteTakers();
            this.renderSessionTools();
        },

        toggleTakingNotes: function () {
            var _this = this, on = !this.takingNotes,
                session = on ? this.state.current : this.notesSession;
            this.setTakingNotes(on);
            if (session) {
                this.post(this.urlFor("takingNotes", session), {on: on})
                    .catch(_this.fail.bind(_this));
            }
        },

        stopTakingNotes: function () {
            if (this.takingNotes) {
                this.toggleTakingNotes();
            }
        },

        // a reload does not stop the recording on the computer
        restoreTakingNotes: function () {
            if (!this.takingNotes && this.state.current &&
                    storage("klap.space.notes." + this.config.room) === String(this.state.current)) {
                this.setTakingNotes(true);
            }
        },

        bindSummary: function () {
            var _this = this, input = $("summary-text");

            $("notes-toggle").addEventListener("click", this.toggleTakingNotes.bind(this));
            $("summary-transcript").addEventListener("change", this.previewSummary.bind(this));
            input.addEventListener("input", function () {
                clearTimeout(_this.timers.preview);
                _this.timers.preview = setTimeout(_this.previewSummary.bind(_this), 400);
            });

            function readFile(file) {
                if (!file) {
                    return;
                }
                var reader = new FileReader();
                reader.onload = function () {
                    input.value = reader.result;
                    _this.previewSummary();
                };
                reader.readAsText(file);
            }

            $("summary-file").addEventListener("change", function (event) {
                readFile(event.target.files[0]);
                event.target.value = "";
            });
            var zone = $("summary-drop");
            zone.addEventListener("dragover", function (event) {
                if (hasFiles(event)) {
                    event.preventDefault();
                }
            });
            zone.addEventListener("drop", function (event) {
                if (hasFiles(event)) {
                    event.preventDefault();
                    event.stopPropagation();
                    readFile(event.dataTransfer.files[0]);
                }
            });

            $("summary-import").addEventListener("click", function () {
                if (!_this.sessionId || !input.value.trim()) {
                    return;
                }
                _this.post(_this.urlFor("summaryImport", _this.sessionId), {
                    markdown: input.value,
                    transcript: $("summary-transcript").checked
                }).then(function () {
                    input.value = "";
                    $("summary-preview").textContent = "";
                    $("summary-transcript-line").hidden = true;
                    _this.notify(gettext("The summary is in this session."));
                    _this.announce("library");
                    _this.loadLibrary();
                }).catch(_this.fail.bind(_this));
            });
        },

        previewSummary: function () {
            var input = $("summary-text"), preview = $("summary-preview");
            if (!this.sessionId || !input.value.trim()) {
                preview.textContent = "";
                $("summary-transcript-line").hidden = true;
                return;
            }
            this.post(this.urlFor("summaryImport", this.sessionId), {
                markdown: input.value,
                transcript: $("summary-transcript").checked,
                preview: true
            }).then(function (data) {
                preview.innerHTML = data.html;  // made safe by render_markdown
                $("summary-transcript-line").hidden = !data.hasTranscript;
            }).catch(this.fail.bind(this));
        }
    };

    assembly.Space = Space;
})(window.arguman = window.arguman || {});
