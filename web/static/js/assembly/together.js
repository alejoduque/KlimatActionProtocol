// More voices in a space: a hand to ask for the word, the queue of who
// speaks next, a quiet round (everyone writes alone first, then all is
// shown at once), and who has not been heard yet. Nothing of this is kept
// on the server: it goes through the room, and each person sends their own
// state again when someone comes in.
//
//   var together = new arguman.assembly.Together({
//       room, presence, element,         // the line in the people strip
//       quiet: element,                  // the box of the quiet round
//       session: function () {},         // the id of the session
//       post: function (lines) {},       // a quiet round ends: share these
//       onChange: function () {}
//   });

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var QUIET_SECONDS = 180;

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) {
            node.className = className;
        }
        if (text !== undefined && text !== null) {
            node.textContent = text;
        }
        return node;
    }

    function button(className, text, title) {
        var node = el("button", className, text);
        node.type = "button";
        if (title) {
            node.title = title;
        }
        return node;
    }

    // a tiny digital clock in 3 x 5 pixels: "2:41"
    var DIGITS = {
        "0": ["###", "#.#", "#.#", "#.#", "###"],
        "1": [".#.", "##.", ".#.", ".#.", "###"],
        "2": ["###", "..#", "###", "#..", "###"],
        "3": ["###", "..#", "###", "..#", "###"],
        "4": ["#.#", "#.#", "###", "..#", "..#"],
        "5": ["###", "#..", "###", "..#", "###"],
        "6": ["###", "#..", "###", "#.#", "###"],
        "7": ["###", "..#", "..#", "..#", "..#"],
        "8": ["###", "#.#", "###", "#.#", "###"],
        "9": ["###", "#.#", "###", "..#", "###"],
        ":": [".", "#", ".", "#", "."]
    };
    var PIXEL = 3, SVG = "http://www.w3.org/2000/svg";

    function clockText(seconds) {
        seconds = Math.max(0, Math.round(seconds));
        return Math.floor(seconds / 60) + ":" + ("0" + seconds % 60).slice(-2);
    }

    function pixelClock(seconds) {
        var text = clockText(seconds), x = 0, cells = [];
        text.split("").forEach(function (character) {
            var glyph = DIGITS[character];
            glyph.forEach(function (row, y) {
                for (var i = 0; i < row.length; i++) {
                    if (row.charAt(i) === "#") {
                        cells.push([x + i, y]);
                    }
                }
            });
            x += glyph[0].length + 1;
        });
        var width = x - 1, icon = document.createElementNS(SVG, "svg");
        icon.setAttribute("viewBox", "0 0 " + width + " 5");
        icon.setAttribute("width", width * PIXEL);
        icon.setAttribute("height", 5 * PIXEL);
        icon.setAttribute("class", "pixel-clock");
        icon.setAttribute("aria-hidden", "true");
        cells.forEach(function (cell) {
            var rect = document.createElementNS(SVG, "rect");
            rect.setAttribute("x", cell[0]);
            rect.setAttribute("y", cell[1]);
            rect.setAttribute("width", 1);
            rect.setAttribute("height", 1);
            icon.appendChild(rect);
        });
        return icon;
    }

    // "2 minutes 41 seconds left", for screen readers
    function clockWords(seconds) {
        var minutes = Math.floor(seconds / 60), rest = seconds % 60;
        return interpolate(gettext("%(minutes)s min %(seconds)s s left"),
                           {minutes: minutes, seconds: rest}, true);
    }

    // who has a hand up, in order: the first ticket first, then the id
    function queueOrder(hands) {
        return Object.keys(hands).filter(function (id) {
            return hands[id] > 0;
        }).sort(function (a, b) {
            // relay ids are numbers: "9" before "10"
            return hands[a] - hands[b] || (Number(a) - Number(b)) ||
                (a < b ? -1 : a > b ? 1 : 0);
        });
    }

    function store(key, value) {
        try {
            if (value === null) {
                localStorage.removeItem(key);
            } else {
                localStorage.setItem(key, value);
            }
        } catch (e) {}
    }

    function read(key) {
        try {
            return localStorage.getItem(key);
        } catch (e) {
            return null;
        }
    }

    function Together(options) {
        this.options = options;
        this.room = options.room;
        this.presence = options.presence;
        this.hand = 0;
        this.quietEnd = 0;
        this.build();
        this.bind();
    }

    Together.prototype = {
        // ------------------------------------------------------- my state

        state: function () {
            return {hand: this.hand, spoke: this.spoke()};
        },

        spokeKey: function () {
            return "klap.space.spoke." + (this.options.session() || "none");
        },

        spoke: function () {
            try {
                return sessionStorage.getItem(this.spokeKey()) === "1";
            } catch (e) {
                return false;
            }
        },

        // this person wrote something in this session
        heard: function () {
            if (this.spoke()) {
                return;
            }
            try {
                sessionStorage.setItem(this.spokeKey(), "1");
            } catch (e) {}
            this.presence.sendState();
            this.render();
        },

        // the people who have not been heard yet in this session (names)
        notHeard: function () {
            var people = this.presence.people;
            return Object.keys(people).filter(function (id) {
                return people[id] && !people[id].spoke;
            }).map(function (id) {
                return people[id].name || gettext("someone");
            });
        },

        // ---------------------------------------------------------- hands

        hands: function () {
            var hands = {}, people = this.presence.people;
            Object.keys(people).forEach(function (id) {
                hands[id] = people[id] && people[id].hand || 0;
            });
            if (this.room.id) {
                hands[this.room.id] = this.hand;
            }
            return hands;
        },

        queue: function () {
            return queueOrder(this.hands());
        },

        nameOf: function (id) {
            if (id === this.room.id) {
                return gettext("you");
            }
            var person = this.presence.people[id];
            return person && person.name || gettext("someone");
        },

        raise: function () {
            if (this.hand) {
                this.hand = 0;
            } else {
                var hands = this.hands(), top = 0;
                Object.keys(hands).forEach(function (id) {
                    top = Math.max(top, hands[id]);
                });
                this.hand = top + 1;
            }
            this.presence.sendState();
            this.changed();
        },

        // the first in the queue had the word: the next one gets it
        moveOn: function () {
            var first = this.queue()[0];
            if (!first) {
                return;
            }
            this.room.broadcast("hand-down", {id: first});
            this.handDown(first);
        },

        handDown: function (id) {
            if (id === this.room.id) {
                this.hand = 0;
                this.presence.sendState();
            } else if (this.presence.people[id]) {
                this.presence.people[id].hand = 0;
            }
            this.changed();
        },

        // the position of a person in the queue, for their tile
        handLabel: function (id) {
            var queue = this.queue(), place = queue.indexOf(id === "me" ? this.room.id : id);
            if (place === -1) {
                return null;
            }
            return place === 0 ? gettext("has the word") :
                interpolate(gettext("hand %(n)s"), {n: place}, true);
        },

        // ---------------------------------------------------- quiet round

        startQuiet: function () {
            if (!this.options.session()) {
                this.options.notify(gettext("Start a session first: the quiet round goes to its notes."));
                return;
            }
            var round = Date.now().toString(36);
            this.room.broadcast("quiet", {round: round, seconds: QUIET_SECONDS});
            this.beginQuiet(round, QUIET_SECONDS);
        },

        beginQuiet: function (round, seconds) {
            var _this = this;
            if (this.round === round) {
                return;
            }
            this.round = round;
            this.quietEnd = Date.now() + seconds * 1000;
            clearInterval(this.quietTimer);
            this.quietTimer = setInterval(function () {
                // 0:00 blinks for two seconds, then all is shown
                if (Date.now() >= _this.quietEnd + 2000) {
                    _this.endQuiet();
                } else {
                    _this.renderQuiet();
                }
            }, 1000);
            this.renderQuiet(true);
        },

        draftKey: function () {
            return "klap.space.quiet." + (this.options.session() || "none");
        },

        // the round ends for everyone: each person shares what they wrote
        endQuiet: function (fromHere) {
            if (!this.round) {
                return;
            }
            if (fromHere) {
                this.room.broadcast("quiet-end", {round: this.round});
            }
            clearInterval(this.quietTimer);
            this.round = null;
            this.shareDraft();
            this.renderQuiet();
        },

        shareDraft: function () {
            var box = this.options.quiet.querySelector("textarea"),
                text = box ? box.value : read(this.draftKey()) || "";
            store(this.draftKey(), null);
            if (box) {
                box.value = "";
            }
            if (text.trim()) {
                this.heard();
                this.options.post(text.trim());
            }
        },

        renderQuiet: function (fresh) {
            var _this = this, box = this.options.quiet;
            if (!this.round) {
                box.hidden = true;
                box.textContent = "";
                if (this.stripRound) {
                    this.stripRound.hidden = true;
                }
                return;
            }
            var left = Math.max(0, Math.round((this.quietEnd - Date.now()) / 1000));
            if (fresh || !box.querySelector("textarea")) {
                box.textContent = "";
                box.hidden = false;
                var head = el("p", "quiet-head");
                head.appendChild(el("strong", null, "// " + gettext("quiet round") + " "));
                this.clockEl = el("span", "quiet-clock");
                head.appendChild(this.clockEl);
                this.clockWordsEl = el("span", "visually-hidden");
                this.clockWordsEl.setAttribute("aria-live", "polite");
                head.appendChild(this.clockWordsEl);
                head.appendChild(document.createTextNode(" :: " + gettext("Everyone writes alone first. Nobody sees it until the end; then all is shown at once.") + " "));
                var now = button("link", gettext("show all now"));
                now.addEventListener("click", function () {
                    _this.endQuiet(true);
                });
                head.appendChild(now);
                box.appendChild(head);
                var area = el("textarea", "quiet-draft");
                area.rows = 4;
                area.placeholder = gettext("Your thoughts. A line like \"but: …\" or \"because: …\" becomes a reason.");
                area.setAttribute("aria-label", gettext("what you write in the quiet round"));
                area.value = read(this.draftKey()) || "";
                area.addEventListener("input", function () {
                    store(_this.draftKey(), area.value);
                });
                box.appendChild(area);
                area.focus();
            }
            this.showClock(left);
        },

        // the pixel clock in the box and in the people strip
        showClock: function (left) {
            var _this = this;
            [this.clockEl, this.stripClock].forEach(function (place) {
                if (place) {
                    place.textContent = "";
                    place.appendChild(pixelClock(left));
                    place.setAttribute("title", clockText(left));
                    place.classList.toggle("is-ending", left <= 0);
                }
            });
            // a screen reader hears it once a minute, not every second
            var minute = Math.ceil(left / 60);
            if (this.clockWordsEl && minute !== this.saidMinute) {
                this.saidMinute = minute;
                this.clockWordsEl.textContent = clockWords(left);
            }
            if (this.stripRound) {
                this.stripRound.hidden = false;
            }
            void _this;
        },

        // ------------------------------------------------------- showing

        build: function () {
            var _this = this, line = this.options.element;
            line.textContent = "";
            this.queueEl = el("p", "voices-queue");
            this.queueEl.setAttribute("aria-live", "polite");
            line.appendChild(this.queueEl);
            var actions = el("p", "voices-actions");
            this.handButton = button("voices-hand", "", gettext("Ask for the word. Your place in the queue shows to everyone."));
            this.handButton.addEventListener("click", function () {
                _this.raise();
            });
            actions.appendChild(this.handButton);
            this.moveOnButton = button("link", gettext("move on"), gettext("The person who had the word is done: the next one gets it."));
            this.moveOnButton.addEventListener("click", function () {
                _this.moveOn();
            });
            actions.appendChild(this.moveOnButton);
            var quiet = button("link", gettext("quiet round"), gettext("Three minutes: everyone writes alone, then all is shown at once. It gives room to people who need time."));
            quiet.addEventListener("click", function () {
                _this.startQuiet();
            });
            actions.appendChild(quiet);
            line.appendChild(actions);
            this.stripRound = el("p", "voices-round");
            this.stripRound.appendChild(document.createTextNode(gettext("quiet round") + " "));
            this.stripClock = el("span", "quiet-clock");
            this.stripRound.appendChild(this.stripClock);
            this.stripRound.hidden = true;
            line.appendChild(this.stripRound);
            this.heardEl = el("p", "voices-heard doc-meta");
            line.appendChild(this.heardEl);
            this.render();
        },

        render: function () {
            var _this = this, queue = this.queue();
            this.handButton.textContent = this.hand ? gettext("lower my hand") : gettext("raise my hand");
            this.handButton.setAttribute("aria-pressed", !!this.hand);
            this.moveOnButton.hidden = !queue.length;
            if (queue.length) {
                this.queueEl.textContent = gettext("has the word") + ": " + this.nameOf(queue[0]) +
                    (queue.length > 1 ? " :: " + gettext("next") + ": " +
                     queue.slice(1).map(function (id) {
                         return _this.nameOf(id);
                     }).join(", ") : "");
            } else {
                this.queueEl.textContent = "";
            }
            this.queueEl.hidden = !queue.length;
            var quiet = this.notHeard();
            this.heardEl.textContent = quiet.length
                ? interpolate(gettext("not heard yet: %(names)s"), {names: quiet.join(", ")}, true)
                : "";
            this.heardEl.hidden = !quiet.length;
        },

        changed: function () {
            var _this = this;
            this.render();
            Object.keys(this.presence.people).forEach(function (id) {
                _this.presence.updateTile(id);
            });
            this.presence.updateTile("me");
            if (this.options.onChange) {
                this.options.onChange();
            }
        },

        bind: function () {
            var _this = this, room = this.room;
            room.on("hand-down", function (from, data) {
                if (data && data.id) {
                    _this.handDown(data.id);
                }
            });
            room.on("quiet", function (from, data) {
                if (data && data.round && data.seconds > 0 && data.seconds <= QUIET_SECONDS) {
                    _this.beginQuiet(data.round, data.seconds);
                }
            });
            room.on("quiet-end", function (from, data) {
                if (data && data.round === _this.round) {
                    _this.endQuiet(false);
                }
            });
            room.on("users", function (users, joined) {
                // someone came in during a round: they join it
                if (_this.round && joined.length) {
                    room.broadcast("quiet", {round: _this.round,
                        seconds: Math.max(1, Math.round((_this.quietEnd - Date.now()) / 1000))});
                }
                _this.render();
            });
            // a draft of a round that ended while this page was closed
            setTimeout(function () {
                if (!_this.round && (read(_this.draftKey()) || "").trim()) {
                    _this.shareDraft();
                }
            }, 4000);
        }
    };

    Together.queueOrder = queueOrder;
    Together.pixelClock = pixelClock;
    assembly.Together = Together;
})(window.arguman = window.arguman || {});
