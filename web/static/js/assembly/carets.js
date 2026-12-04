// Where each person is in the notes: a blinking block in their colour
// (colours.js), the prompt of their writing. Yours too, in your colour.
//
// The place goes as a Yjs relative position, so it stays on the same
// character while others write above it. It goes peer to peer (or through
// the relay) and is never kept. Textareas show it through a layer over
// them: a hidden copy of the textarea measures where the character is.
//
//   new arguman.assembly.Carets({
//       room, root,                  // root: the scrolling box of the notes
//       pad,                         // pad.js: doc, session, slotText(name)
//       colourOf(id), nameOf(id)     // id: "me" or the id in the room
//   });
//
// A textarea takes part when it has data-slot="<name of its Yjs text>".

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var SEND_EVERY = 120,    // ms, at most
        AGAIN_EVERY = 5000,  // the place again, for those who just came
        FORGET_AFTER = 16000,
        NAME_SHOWN = 2200;

    var COPIED = ["direction", "boxSizing", "width", "height", "overflowX", "overflowY",
                  "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth",
                  "borderStyle", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft",
                  "fontStyle", "fontVariant", "fontWeight", "fontStretch", "fontSize",
                  "lineHeight", "fontFamily", "textAlign", "textTransform", "textIndent",
                  "letterSpacing", "wordSpacing", "tabSize"];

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

    function slotOf(node) {
        return node && node.tagName === "TEXTAREA" ? node.getAttribute("data-slot") : null;
    }

    function Carets(options) {
        this.options = options;
        this.room = options.room;
        this.root = options.root;
        this.pad = options.pad;
        this.remote = {};   // id -> {s, f, p, at}
        this.marks = {};    // id -> {el, name, place}
        this.layer = el("div", "caret-layer");
        this.layer.setAttribute("aria-hidden", "true");
        this.root.appendChild(this.layer);
        this.mirror = el("div", "caret-mirror");
        this.mirror.setAttribute("aria-hidden", "true");
        document.body.appendChild(this.mirror);
        this.bind();
    }

    Carets.prototype = {
        bind: function () {
            var _this = this, root = this.root, room = this.room;

            // ours: send where we are, and draw our own block
            document.addEventListener("selectionchange", function () {
                if (slotOf(document.activeElement)) {
                    _this.moved();
                }
            });
            ["input", "keyup", "click", "focusin"].forEach(function (name) {
                root.addEventListener(name, function (event) {
                    if (slotOf(event.target)) {
                        _this.moved();
                    }
                });
            });
            root.addEventListener("focusout", function (event) {
                if (slotOf(event.target)) {
                    // the focus may go to another textarea of the notes
                    setTimeout(function () {
                        if (!slotOf(document.activeElement) ||
                                !root.contains(document.activeElement)) {
                            _this.sent = null;
                            _this.send({f: null});
                            _this.renderSoon();
                        }
                    }, 0);
                }
            });
            // a textarea that scrolls inside
            root.addEventListener("scroll", function () {
                _this.renderSoon();
            }, true);
            window.addEventListener("resize", function () {
                _this.renderSoon();
            });

            // theirs
            room.on("caret", function (from, data) {
                if (!data || typeof data !== "object") {
                    return;
                }
                if (!data.f) {
                    delete _this.remote[from];
                } else {
                    _this.remote[from] = {s: data.s, f: String(data.f), p: data.p, at: Date.now()};
                }
                _this.renderSoon();
            });
            room.on("left", function (id) {
                delete _this.remote[id];
                _this.renderSoon();
            });
            room.on("users", function (users, joined) {
                if (joined.length && _this.sent) {
                    _this.sendNow();
                }
            });

            setInterval(function () {
                var now = Date.now();
                Object.keys(_this.remote).forEach(function (id) {
                    if (now - _this.remote[id].at > FORGET_AFTER) {
                        delete _this.remote[id];
                    }
                });
                if (_this.sent && slotOf(document.activeElement)) {
                    _this.sendNow();
                }
                _this.render();
            }, AGAIN_EVERY);
        },

        // a change of the doc (anyone's typing) moves the blocks
        attach: function (doc) {
            var _this = this;
            if (doc) {
                doc.on("update", function () {
                    _this.renderSoon();
                });
            }
            this.remote = {};
            this.renderSoon();
        },

        // ------------------------------------------------------------ ours

        moved: function () {
            var _this = this, textarea = document.activeElement,
                name = slotOf(textarea), text = name && this.pad.slotText(name);
            this.renderSoon();
            if (!text || !this.pad.session) {
                return;
            }
            var index = Math.min(textarea.selectionEnd, text.length);
            this.sent = {f: name, p: Y.relativePositionToJSON(
                Y.createRelativePositionFromTypeIndex(text, index))};
            if (!this.sendTimer) {
                this.sendTimer = setTimeout(function () {
                    _this.sendTimer = null;
                    _this.sendNow();
                }, SEND_EVERY);
            }
        },

        sendNow: function () {
            if (this.sent) {
                this.send(this.sent);
            }
        },

        send: function (data) {
            data.s = this.pad.session;
            this.room.sendFrame("caret", data, true);
        },

        // ---------------------------------------------------------- drawing

        renderSoon: function () {
            var _this = this;
            if (!this.frame) {
                this.frame = requestAnimationFrame(function () {
                    _this.frame = null;
                    _this.render();
                });
            }
        },

        render: function () {
            var _this = this, seen = {}, pad = this.pad;
            Object.keys(this.remote).forEach(function (id) {
                var mark = _this.remote[id];
                if (mark.s !== pad.session || !pad.doc) {
                    return;
                }
                var text = pad.slotText(mark.f), index = null;
                try {
                    var found = Y.createAbsolutePositionFromRelativePosition(
                        Y.createRelativePositionFromJSON(mark.p), pad.doc);
                    if (found && found.type === text) {
                        index = found.index;
                    }
                } catch (e) {}
                if (index !== null && _this.draw(id, mark.f, index)) {
                    seen[id] = true;
                }
            });

            // our own block, where the selection is one point
            var active = document.activeElement, name = slotOf(active);
            if (name && this.root.contains(active) && !active.disabled &&
                    active.selectionStart === active.selectionEnd &&
                    this.draw("me", name, active.selectionEnd, active)) {
                seen.me = true;
                active.classList.add("has-block-caret");
            }
            Array.prototype.forEach.call(
                this.root.querySelectorAll("textarea.has-block-caret"), function (area) {
                    if (!seen.me || area !== active) {
                        area.classList.remove("has-block-caret");
                    }
                });

            Object.keys(this.marks).forEach(function (id) {
                if (!seen[id]) {
                    _this.marks[id].el.remove();
                    delete _this.marks[id];
                }
            });
        },

        textareaOf: function (name) {
            var areas = this.root.querySelectorAll("textarea[data-slot]");
            for (var i = 0; i < areas.length; i++) {
                if (areas[i].getAttribute("data-slot") === name) {
                    return areas[i];
                }
            }
            return null;
        },

        // returns false when it cannot be drawn now
        draw: function (id, name, index, textarea) {
            textarea = textarea || this.textareaOf(name);
            var colour = this.options.colourOf(id);
            if (!textarea || !colour || !textarea.offsetParent) {
                return false;
            }
            var spot = this.measure(textarea, Math.min(index, textarea.value.length));
            if (!spot) {
                return false;
            }
            var area = textarea.getBoundingClientRect(), box = this.root.getBoundingClientRect(),
                top = area.top - box.top + this.root.scrollTop + spot.top - textarea.scrollTop,
                left = area.left - box.left + this.root.scrollLeft + spot.left - textarea.scrollLeft;
            // out of the textarea (scrolled away inside it)
            if (spot.top - textarea.scrollTop < 0 ||
                    spot.top - textarea.scrollTop + spot.height > textarea.clientHeight + 2) {
                return false;
            }

            var mark = this.marks[id], place = name + ":" + index;
            if (!mark) {
                mark = this.marks[id] = {el: el("span", "caret-block" + (id === "me" ? " is-me" : ""))};
                mark.name = el("span", "caret-name");
                mark.el.appendChild(mark.name);
                this.layer.appendChild(mark.el);
            }
            mark.el.style.setProperty("--person", colour);
            mark.el.style.top = top + "px";
            mark.el.style.left = left + "px";
            mark.el.style.height = spot.height + "px";
            mark.el.style.width = spot.width + "px";
            if (mark.place !== place) {
                mark.place = place;
                // a caret that moves is shown fully, then blinks again
                mark.el.classList.remove("is-blinking");
                void mark.el.offsetWidth;
                mark.el.classList.add("is-blinking");
                if (id !== "me") {
                    mark.name.textContent = this.options.nameOf(id) || "";
                    mark.el.classList.add("is-fresh");
                    clearTimeout(mark.timer);
                    mark.timer = setTimeout(function () {
                        mark.el.classList.remove("is-fresh");
                    }, NAME_SHOWN);
                }
            }
            return true;
        },

        // where the character at index is drawn, inside the textarea
        measure: function (textarea, index) {
            var mirror = this.mirror, style = window.getComputedStyle(textarea);
            COPIED.forEach(function (property) {
                mirror.style[property] = style[property];
            });
            mirror.style.height = "auto";
            mirror.style.overflow = "hidden";
            var value = textarea.value;
            mirror.textContent = value.slice(0, index);
            var mark = el("span", null, value.charAt(index) && value.charAt(index) !== "\n"
                ? value.charAt(index) : " ");
            mirror.appendChild(mark);
            var lineHeight = parseFloat(style.lineHeight);
            if (!isFinite(lineHeight)) {
                lineHeight = parseFloat(style.fontSize) * 1.3;
            }
            return {
                top: mark.offsetTop + parseFloat(style.borderTopWidth),
                left: mark.offsetLeft + parseFloat(style.borderLeftWidth),
                height: lineHeight,
                width: Math.max(mark.offsetWidth, parseFloat(style.fontSize) * 0.6)
            };
        }
    };

    assembly.Carets = Carets;
})(window.arguman = window.arguman || {});
