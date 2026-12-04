// The board of a session: cards (documents and short notes) and what people
// draw between them: arrows that say how one idea answers another (the
// reason types of the claim map), hairlines, boxes and words.
//
// It lives in the Yjs doc of the notes (pad.js), in two maps, so it goes to
// the others, is repaired and is saved with the notes:
//   board-cards:  id -> {kind: "doc", item, title, x, y}
//                      | {kind: "note", text, x, y, from: "notes"?}
//   board-shapes: id -> {tool: "arrow", pts: [x1, y1, x2, y2], from, to, rel}
//                      | {tool: "line", pts: [x, y, ...]}
//                      | {tool: "box", pts: [x1, y1, x2, y2]}
//                      | {tool: "text", pts: [x, y], text}
// Values are plain objects; a change writes the whole value again.
// Coordinates are board units (CSS pixels at 100%).

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var SVG = "http://www.w3.org/2000/svg",
        ORIGIN = "board",
        HAND_EVERY = 50,       // ms between two places of our hand
        HAND_FORGET = 5000,
        CARD_WIDTH = 220,
        LINE_HEIGHT = 18,
        CHAR_WIDTH = 9,          // Courier at 15px
        MIN_ZOOM = 0.2, MAX_ZOOM = 3,
        HIT = 7,                 // screen pixels
        DOUBLE = {but: true, opposition: true},
        TOOLS = ["select", "arrow", "line", "box", "text", "erase"],
        KEYS = {v: "select", a: "arrow", l: "line", b: "box", t: "text", e: "erase"};

    function svg(name, attributes, parent) {
        var node = document.createElementNS(SVG, name);
        Object.keys(attributes || {}).forEach(function (key) {
            node.setAttribute(key, attributes[key]);
        });
        if (parent) {
            parent.appendChild(node);
        }
        return node;
    }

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

    // a hand of 9 x 9 pixels, the corner to drag an element by
    var HAND = [
        "..#.#.#..",
        "..#.#.#..",
        "#.#.#.#..",
        "#.#####..",
        "#######..",
        ".######..",
        ".######..",
        "..####...",
        "..####..."
    ];

    function handIcon() {
        var icon = svg("svg", {viewBox: "0 0 9 9", width: "13", height: "13",
                               "aria-hidden": "true", "class": "hand-icon"});
        HAND.forEach(function (row, y) {
            for (var x = 0; x < row.length; x++) {
                if (row.charAt(x) === "#") {
                    svg("rect", {x: x, y: y, width: 1, height: 1}, icon);
                }
            }
        });
        return icon;
    }

    function handle(kind, id) {
        var node = el("span", "board-handle");
        node.setAttribute("data-" + kind, id);
        node.setAttribute("role", "button");
        node.setAttribute("aria-label", gettext("drag"));
        node.title = gettext("Drag me to move it.");
        node.appendChild(handIcon());
        return node;
    }

    function newId() {
        return Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
    }

    function round(n) {
        return Math.round(n * 10) / 10;
    }

    function distanceToSegment(px, py, x1, y1, x2, y2) {
        var dx = x2 - x1, dy = y2 - y1, length = dx * dx + dy * dy,
            t = length ? Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / length)) : 0;
        return Math.sqrt(Math.pow(px - x1 - t * dx, 2) + Math.pow(py - y1 - t * dy, 2));
    }

    // fewer points, the same line (Ramer-Douglas-Peucker)
    function simplify(points, tolerance) {
        if (points.length <= 4) {
            return points;
        }
        var last = points.length - 2, keep = new Array(points.length / 2), stack = [[0, last]];
        keep[0] = keep[last / 2] = true;
        while (stack.length) {
            var range = stack.pop(), a = range[0], b = range[1], far = -1, index = 0;
            for (var i = a + 2; i < b; i += 2) {
                var d = distanceToSegment(points[i], points[i + 1], points[a], points[a + 1],
                                          points[b], points[b + 1]);
                if (d > far) {
                    far = d;
                    index = i;
                }
            }
            if (far > tolerance) {
                keep[index / 2] = true;
                stack.push([a, index], [index, b]);
            }
        }
        var out = [];
        for (var j = 0; j < points.length; j += 2) {
            if (keep[j / 2]) {
                out.push(round(points[j]), round(points[j + 1]));
            }
        }
        return out;
    }

    // the end of a line from a box centre towards (px, py), on the border
    function clipToBox(box, px, py) {
        var cx = box.x + box.w / 2, cy = box.y + box.h / 2,
            dx = px - cx, dy = py - cy;
        if (!dx && !dy) {
            return [cx, cy];
        }
        var t = Math.min(dx ? (box.w / 2 + 4) / Math.abs(dx) : Infinity,
                         dy ? (box.h / 2 + 4) / Math.abs(dy) : Infinity);
        t = Math.min(t, 1);
        return [cx + dx * t, cy + dy * t];
    }

    function wrap(text, width) {
        var lines = [];
        String(text || "").split("\n").forEach(function (paragraph) {
            var line = "";
            paragraph.split(" ").forEach(function (word) {
                while (word.length > width) {
                    if (line) {
                        lines.push(line);
                        line = "";
                    }
                    lines.push(word.slice(0, width));
                    word = word.slice(width);
                }
                if (!line) {
                    line = word;
                } else if (line.length + 1 + word.length <= width) {
                    line += " " + word;
                } else {
                    lines.push(line);
                    line = word;
                }
            });
            lines.push(line);
        });
        return lines;
    }

    function Board(options) {
        this.options = options;
        this.element = options.element;
        this.view = {x: 40, y: 40, z: 1};
        this.tool = "select";
        this.rel = "";
        this.selected = null;     // {type: "card"|"shape", id}
        this.visible = false;
        this.boxes = {};
        this.cardEls = {};
        this.pointers = {};
        this.build();
        this.bind();
    }

    Board.prototype = {
        // ------------------------------------------------------------ data

        attach: function (doc, session) {
            this.detach();
            if (!doc) {
                return;
            }
            var _this = this;
            this.doc = doc;
            this.session = session;
            Object.keys(this.hands || {}).forEach(this.dropHand, this);
            this.cards = doc.getMap("board-cards");
            this.shapes = doc.getMap("board-shapes");
            this.undo = new Y.UndoManager([this.cards, this.shapes],
                                          {trackedOrigins: new Set([ORIGIN])});
            this.observer = function () {
                _this.renderSoon();
                _this.options.onChange && _this.options.onChange();
            };
            this.cards.observe(this.observer);
            this.shapes.observe(this.observer);
            this.loadView();
            this.renderSoon();
        },

        detach: function () {
            if (this.cards) {
                this.cards.unobserve(this.observer);
                this.shapes.unobserve(this.observer);
                this.undo.destroy();
            }
            this.doc = this.cards = this.shapes = this.undo = null;
            this.selected = null;
            this.cancelEdit();
            this.renderSoon();
        },

        isEmpty: function () {
            return !this.cards || (!this.cards.size && !this.shapes.size);
        },

        change: function (fn) {
            if (this.doc) {
                this.doc.transact(fn, ORIGIN);
            }
        },

        setShape: function (id, value) {
            var _this = this;
            this.change(function () {
                _this.shapes.set(id, value);
            });
        },

        setCard: function (id, value) {
            var _this = this;
            this.change(function () {
                _this.cards.set(id, value);
            });
        },

        remove: function (selected) {
            var _this = this;
            this.change(function () {
                (selected.type === "card" ? _this.cards : _this.shapes).delete(selected.id);
            });
            if (this.selected && this.selected.id === selected.id) {
                this.selected = null;
            }
        },

        // ------------------------------------------------------------ view

        build: function () {
            var element = this.element;
            element.classList.add("board");
            element.tabIndex = 0;
            element.setAttribute("role", "application");
            element.setAttribute("aria-label", gettext("the board of this session"));
            this.layer = el("div", "board-layer");
            this.svg = svg("svg", {"class": "board-shapes", "aria-hidden": "true"});
            var defs = svg("defs", {}, this.svg),
                head = svg("marker", {id: "board-head", viewBox: "0 0 10 10", refX: "9", refY: "5",
                                       markerWidth: "9", markerHeight: "9", orient: "auto-start-reverse",
                                       markerUnits: "userSpaceOnUse"}, defs);
            svg("path", {d: "M0 0 L10 5 L0 10 z", "class": "board-head"}, head);
            this.drawn = svg("g", {}, this.svg);
            this.draft = svg("g", {"class": "is-draft"}, this.svg);
            this.layer.appendChild(this.svg);
            this.cardLayer = el("div", "board-cards");
            this.layer.appendChild(this.cardLayer);
            this.handleLayer = el("div", "board-handles");
            this.layer.appendChild(this.handleLayer);
            element.appendChild(this.layer);
            this.empty = el("p", "board-empty");
            element.appendChild(this.empty);
            this.buildTools();
        },

        buildTools: function () {
            var _this = this, tools = this.options.tools, names = {
                select: [gettext("move"), gettext("Move cards and the board. Click a line to choose it. (V)")],
                arrow: [gettext("arrow"), gettext("Draw an arrow from one card to another. Choose first what it says. (A)")],
                line: [gettext("line"), gettext("Draw a thin line by hand. (L)")],
                box: [gettext("box"), gettext("Draw a box around ideas that belong together. (B)")],
                text: [gettext("text"), gettext("Write a few words on the board. (T)")],
                erase: [gettext("erase"), gettext("Click or drag over what you want to take away. (E)")]
            };
            tools.textContent = "";
            var row = el("div", "board-toolrow");
            this.toolButtons = {};
            TOOLS.forEach(function (tool) {
                var button = el("button", "board-tool", names[tool][0]);
                button.type = "button";
                button.title = names[tool][1];
                button.addEventListener("click", function () {
                    _this.setTool(tool);
                });
                _this.toolButtons[tool] = button;
                row.appendChild(button);
            });
            row.appendChild(el("span", "board-sep", "::"));
            [["+ " + gettext("card"), gettext("A card with words. With text selected in the notes, the card takes it."),
              function () { _this.addNoteCard(); }],
             ["+ " + gettext("documents"), gettext("Put the documents of this session on the board."),
              function () { _this.addSessionDocs(); }],
             ["+ " + gettext("date"), gettext("Plan a meeting from the board: it goes on a card, in the notes, and in a calendar."),
              function () { _this.planDate(); }],
             [gettext("undo"), gettext("Take back your last change on the board. (Ctrl+Z)"),
              function () { _this.undo && _this.undo.undo(); }],
             [gettext("redo"), gettext("Do it again. (Ctrl+Shift+Z)"),
              function () { _this.undo && _this.undo.redo(); }]
            ].forEach(function (action) {
                var button = el("button", "link", action[0]);
                button.type = "button";
                button.title = action[1];
                button.addEventListener("click", action[2]);
                row.appendChild(button);
            });
            row.appendChild(el("span", "board-sep", "::"));
            var zoomOut = el("button", "link", "−"), zoomIn = el("button", "link", "+"),
                fit = el("button", "link", gettext("fit"));
            this.zoomLabel = el("button", "link board-zoom", "100%");
            [zoomOut, this.zoomLabel, zoomIn, fit].forEach(function (button) {
                button.type = "button";
                row.appendChild(button);
            });
            zoomOut.title = gettext("smaller");
            zoomIn.title = gettext("bigger");
            this.zoomLabel.title = gettext("back to 100%");
            fit.title = gettext("Show all of the board.");
            zoomOut.addEventListener("click", function () { _this.zoomBy(1 / 1.25); });
            zoomIn.addEventListener("click", function () { _this.zoomBy(1.25); });
            this.zoomLabel.addEventListener("click", function () { _this.zoomBy(1 / _this.view.z); });
            fit.addEventListener("click", function () { _this.fit(); });
            tools.appendChild(row);

            // what an arrow says: the reason types of the claim map
            var kinds = this.kindRow = el("div", "instruments board-kinds");
            kinds.setAttribute("role", "group");
            kinds.setAttribute("aria-label", gettext("what the arrow says"));
            [{"class": "", label: gettext("source"), help: gettext("only a link, no reason")}]
                .concat(this.options.relations).forEach(function (relation) {
                    var button = el("button", "instrument t-" + (relation["class"] || "source"),
                                    relation.label);
                    button.type = "button";
                    button.title = relation.help;
                    button.setAttribute("data-rel", relation["class"]);
                    button.addEventListener("click", function () {
                        _this.setRel(relation["class"]);
                    });
                    kinds.appendChild(button);
                });
            tools.appendChild(kinds);
            this.setTool("select");
            this.setRel("");
        },

        setTool: function (tool) {
            this.tool = tool;
            Object.keys(this.toolButtons).forEach(function (name) {
                this.toolButtons[name].setAttribute("aria-pressed", name === tool);
            }, this);
            this.kindRow.hidden = tool !== "arrow";
            this.element.setAttribute("data-tool", tool);
            if (tool !== "select") {
                this.select(null);
            }
        },

        setRel: function (rel) {
            this.rel = rel;
            Array.prototype.forEach.call(this.kindRow.children, function (button) {
                button.setAttribute("aria-pressed", button.getAttribute("data-rel") === rel);
            });
            // a chosen arrow takes the new type
            if (this.selected && this.selected.type === "shape") {
                var shape = this.shapes && this.shapes.get(this.selected.id);
                if (shape && shape.tool === "arrow") {
                    this.setShape(this.selected.id, Object.assign({}, shape, {rel: rel}));
                }
            }
        },

        relation: function (name) {
            return this.options.relations.filter(function (relation) {
                return relation["class"] === name;
            })[0];
        },

        show: function (visible) {
            this.visible = visible;
            if (visible) {
                this.render();
            }
        },

        loadView: function () {
            try {
                var kept = JSON.parse(localStorage.getItem("klap.board.view." + this.session));
                if (kept && isFinite(kept.x) && isFinite(kept.y) && isFinite(kept.z)) {
                    this.view = kept;
                }
            } catch (e) {}
            this.applyView();
        },

        keepView: function () {
            var view = this.view, session = this.session;
            clearTimeout(this.viewTimer);
            this.viewTimer = setTimeout(function () {
                try {
                    localStorage.setItem("klap.board.view." + session, JSON.stringify(view));
                } catch (e) {}
            }, 400);
        },

        applyView: function () {
            var view = this.view;
            this.layer.style.transform = "translate(" + view.x + "px," + view.y + "px) scale(" + view.z + ")";
            this.zoomLabel.textContent = Math.round(view.z * 100) + "%";
            this.element.style.setProperty("--board-zoom", view.z);
        },

        zoomAt: function (factor, sx, sy) {
            var view = this.view, z = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, view.z * factor));
            view.x = sx - (sx - view.x) * z / view.z;
            view.y = sy - (sy - view.y) * z / view.z;
            view.z = z;
            this.applyView();
            this.keepView();
        },

        zoomBy: function (factor) {
            var rect = this.element.getBoundingClientRect();
            this.zoomAt(factor, rect.width / 2, rect.height / 2);
        },

        fit: function () {
            var bounds = this.bounds(), rect = this.element.getBoundingClientRect();
            if (!bounds || !rect.width) {
                this.view = {x: 40, y: 40, z: 1};
            } else {
                var z = Math.max(MIN_ZOOM, Math.min(1.5, (rect.width - 40) / (bounds.w || 1),
                                                    (rect.height - 40) / (bounds.h || 1)));
                this.view = {z: z, x: (rect.width - bounds.w * z) / 2 - bounds.x * z,
                             y: (rect.height - bounds.h * z) / 2 - bounds.y * z};
            }
            this.applyView();
            this.keepView();
        },

        // ------------------------------------------ the hands of the others

        // Where each person points on the board: their pixel hand, in their
        // colour. The place goes in board units, so each person may zoom
        // and scroll as they like. Nothing of it is kept.
        // options: room, colourOf(id), nameOf(id)
        bindHands: function (options) {
            var _this = this, element = this.element, room = options.room,
                last = 0, timer = null, pending = null;
            this.handOptions = options;
            this.hands = {};
            this.handLayer = el("div", "board-hands");
            this.handLayer.setAttribute("aria-hidden", "true");
            this.layer.appendChild(this.handLayer);

            function flush() {
                timer = null;
                if (pending) {
                    room.sendFrame("hand", pending, true);
                    pending = null;
                    last = Date.now();
                }
            }

            function send(data) {
                data.s = _this.session;
                pending = data;
                if (!timer) {
                    timer = setTimeout(flush, Math.max(0, HAND_EVERY - (Date.now() - last)));
                }
            }

            element.addEventListener("pointermove", function (event) {
                if (_this.doc && _this.visible) {
                    var p = _this.point(event);
                    send({x: Math.round(p.x), y: Math.round(p.y)});
                }
            });
            element.addEventListener("pointerleave", function () {
                if (_this.doc) {
                    send({x: null});
                }
            });

            room.on("hand", function (from, data) {
                if (!data || data.s !== _this.session || typeof data.x !== "number" ||
                        typeof data.y !== "number" || !isFinite(data.x) || !isFinite(data.y)) {
                    _this.dropHand(from);
                    return;
                }
                _this.showHand(from, data.x, data.y);
            });
            room.on("left", function (id) {
                _this.dropHand(id);
            });
            setInterval(function () {
                var now = Date.now();
                Object.keys(_this.hands).forEach(function (id) {
                    if (now - _this.hands[id].at > HAND_FORGET) {
                        _this.dropHand(id);
                    }
                });
            }, 1000);
        },

        showHand: function (id, x, y) {
            var hand = this.hands[id];
            if (!hand) {
                hand = this.hands[id] = {el: el("div", "board-hand")};
                hand.el.appendChild(handIcon());
                hand.name = el("span", "board-hand-name");
                hand.el.appendChild(hand.name);
                this.handLayer.appendChild(hand.el);
            }
            hand.at = Date.now();
            hand.el.style.left = x + "px";
            hand.el.style.top = y + "px";
            this.colourHand(id);
        },

        colourHand: function (id) {
            var hand = this.hands && this.hands[id], options = this.handOptions;
            if (hand) {
                hand.el.style.setProperty("--person", options.colourOf(id) || "var(--paper)");
                hand.name.textContent = options.nameOf(id) || "";
            }
        },

        // the colours changed (someone came or left)
        recolourHands: function () {
            Object.keys(this.hands || {}).forEach(this.colourHand, this);
        },

        dropHand: function (id) {
            if (this.hands && this.hands[id]) {
                this.hands[id].el.remove();
                delete this.hands[id];
            }
        },

        // from a pointer event to board units
        point: function (event) {
            var rect = this.element.getBoundingClientRect(), view = this.view;
            return {x: (event.clientX - rect.left - view.x) / view.z,
                    y: (event.clientY - rect.top - view.y) / view.z,
                    sx: event.clientX - rect.left, sy: event.clientY - rect.top};
        },

        // a place in view for something new
        centre: function () {
            var rect = this.element.getBoundingClientRect(), view = this.view;
            return {x: (rect.width / 2 - view.x) / view.z - CARD_WIDTH / 2,
                    y: (rect.height / 3 - view.y) / view.z};
        },

        // ---------------------------------------------------------- render

        renderSoon: function () {
            var _this = this;
            if (this.frame) {
                return;
            }
            this.frame = requestAnimationFrame(function () {
                _this.frame = null;
                _this.render();
            });
        },

        render: function () {
            this.renderCards();
            if (this.visible) {
                this.measure();
            }
            this.renderShapes();
            var empty = this.isEmpty();
            this.empty.hidden = !empty || !this.cards;
            this.empty.textContent = gettext("The board is empty. Put documents and cards here, and connect them with arrows: \"+ documents\", \"+ card\", or drag a document from the list.");
        },

        renderCards: function () {
            var _this = this, seen = {};
            if (this.cards) {
                this.cards.forEach(function (card, id) {
                    seen[id] = true;
                    var node = _this.cardEls[id], key = JSON.stringify(card) + _this.docKey(card);
                    if (!node) {
                        node = _this.cardEls[id] = el("div", "board-card");
                        node.setAttribute("data-card", id);
                        _this.cardLayer.appendChild(node);
                    }
                    if (node.getAttribute("data-key") !== key) {
                        node.setAttribute("data-key", key);
                        _this.fillCard(node, card);
                    }
                    node.style.left = card.x + "px";
                    node.style.top = card.y + "px";
                    node.classList.toggle("is-selected", !!(_this.selected &&
                        _this.selected.type === "card" && _this.selected.id === id));
                });
            }
            Object.keys(this.cardEls).forEach(function (id) {
                if (!seen[id]) {
                    _this.cardEls[id].remove();
                    delete _this.cardEls[id];
                    delete _this.boxes[id];
                }
            });
        },

        docKey: function (card) {
            var item = card.kind === "doc" && this.options.item(card.item);
            return item ? item.title + "|" + item.relation + "|" + item.removed : "";
        },

        fillCard: function (node, card) {
            node.textContent = "";
            node.appendChild(handle("card", node.getAttribute("data-card")));
            if (card.kind === "doc") {
                var item = this.options.item(card.item) || {title: card.title || "#" + card.item},
                    relation = this.relation(item.relation);
                node.className = "board-card board-doc t-" + (relation ? relation["class"] : "source") +
                                 (item.removed ? " is-removed" : "");
                node.appendChild(el("span", "board-card-kind",
                    relation ? relation.label : gettext("source")));
                var title = el("span", "board-card-title", item.title);
                node.appendChild(title);
                node.title = gettext("Click to open the document.");
            } else {
                node.className = "board-card board-note" + (card.from === "notes" ? " from-notes" : "");
                if (card.from === "notes") {
                    node.appendChild(el("span", "board-card-kind", gettext("from the notes")));
                }
                node.appendChild(el("span", "board-card-text", card.text || ""));
                node.title = gettext("Double-click to change the words.");
            }
        },

        measure: function () {
            var _this = this;
            if (!this.cards) {
                return;
            }
            this.cards.forEach(function (card, id) {
                var node = _this.cardEls[id];
                if (node) {
                    _this.boxes[id] = {x: card.x, y: card.y,
                                       w: node.offsetWidth || CARD_WIDTH,
                                       h: node.offsetHeight || LINE_HEIGHT * 2};
                }
            });
        },

        // a card that is not measured yet (board hidden): an estimate
        box: function (id) {
            var card = this.cards && this.cards.get(id);
            if (!card) {
                return null;
            }
            var box = this.boxes[id];
            if (box && box.x === card.x && box.y === card.y) {
                return box;
            }
            return {x: card.x, y: card.y, w: box ? box.w : CARD_WIDTH, h: box ? box.h : LINE_HEIGHT * 3};
        },

        ends: function (shape) {
            var pts = shape.pts, from = shape.from && this.box(shape.from),
                to = shape.to && this.box(shape.to),
                a = from ? [from.x + from.w / 2, from.y + from.h / 2] : [pts[0], pts[1]],
                b = to ? [to.x + to.w / 2, to.y + to.h / 2] : [pts[2], pts[3]];
            if (from) {
                a = clipToBox(from, b[0], b[1]);
            }
            if (to) {
                b = clipToBox(to, a[0], a[1]);
            }
            return [a[0], a[1], b[0], b[1]];
        },

        renderShapes: function () {
            var _this = this, group = this.drawn, hands = this.handleLayer,
                dragged = this.action && this.action.type === "shape" ? this.action : null;
            group.textContent = "";
            hands.textContent = "";
            if (this.shapes) {
                this.shapes.forEach(function (shape, id) {
                    var selected = _this.selected && _this.selected.type === "shape" &&
                                   _this.selected.id === id;
                    if (dragged && dragged.id === id) {
                        shape = Object.assign({}, shape, {pts: dragged.pts});
                    }
                    _this.drawShape(group, shape, selected);
                    var corner = _this.cornerOf(shape);
                    if (corner) {
                        var hand = handle("shape", id);
                        hand.style.left = (corner[0] - 16) + "px";
                        hand.style.top = (corner[1] - 16) + "px";
                        hand.classList.toggle("is-selected", !!selected);
                        hands.appendChild(hand);
                    }
                });
            }
            this.fitSvg();
        },

        // the top left of a shape, for its hand; none for an arrow that
        // hangs on cards (it moves with them)
        cornerOf: function (shape) {
            var pts = shape.pts || [];
            if (shape.tool === "arrow" && (shape.from || shape.to)) {
                return null;
            }
            if (pts.length < 2) {
                return null;
            }
            var x = Infinity, y = Infinity;
            for (var i = 0; i + 1 < pts.length; i += 2) {
                x = Math.min(x, pts[i]);
                y = Math.min(y, pts[i + 1]);
            }
            return [x, y];
        },

        drawShape: function (group, shape, selected) {
            var g = svg("g", {"class": "b-" + shape.tool + (selected ? " is-selected" : "")}, group),
                pts = shape.pts || [];
            if (shape.tool === "arrow") {
                var e = this.ends(shape), d = "M" + e[0] + " " + e[1] + " L" + e[2] + " " + e[3],
                    rel = shape.rel || "source";
                svg("path", {d: d, "class": "t-" + rel, "marker-end": "url(#board-head)"}, g);
                if (DOUBLE[rel]) {
                    svg("path", {d: d, "class": "thread-gap"}, g);
                }
                var relation = this.relation(shape.rel);
                if (relation) {
                    var label = svg("text", {x: (e[0] + e[2]) / 2, y: (e[1] + e[3]) / 2 - 4,
                                             "class": "b-label", "text-anchor": "middle"}, g);
                    label.textContent = relation.label;
                }
            } else if (shape.tool === "line" && pts.length >= 4) {
                var line = "M" + pts[0] + " " + pts[1];
                for (var i = 2; i < pts.length; i += 2) {
                    line += " L" + pts[i] + " " + pts[i + 1];
                }
                svg("path", {d: line}, g);
            } else if (shape.tool === "box" && pts.length === 4) {
                svg("rect", {x: Math.min(pts[0], pts[2]), y: Math.min(pts[1], pts[3]),
                             width: Math.abs(pts[2] - pts[0]), height: Math.abs(pts[3] - pts[1])}, g);
            } else if (shape.tool === "text" && pts.length >= 2) {
                var text = svg("text", {x: pts[0], y: pts[1] + 14, "class": "b-words"}, g);
                String(shape.text || "").split("\n").forEach(function (line, index) {
                    var span = svg("tspan", {x: pts[0], dy: index ? LINE_HEIGHT : 0}, text);
                    span.textContent = line || " ";
                });
            }
        },

        // the svg box takes in everything that is drawn
        fitSvg: function () {
            var box;
            try {
                box = this.drawn.getBBox();
            } catch (e) {
                box = null;
            }
            var draft = null;
            try {
                draft = this.draft.firstChild ? this.draft.getBBox() : null;
            } catch (e) {}
            var x1 = Math.min(box ? box.x : 0, draft ? draft.x : Infinity, 0),
                y1 = Math.min(box ? box.y : 0, draft ? draft.y : Infinity, 0),
                x2 = Math.max(box ? box.x + box.width : 1, draft ? draft.x + draft.width : -Infinity, 1),
                y2 = Math.max(box ? box.y + box.height : 1, draft ? draft.y + draft.height : -Infinity, 1),
                margin = 20;
            x1 -= margin;
            y1 -= margin;
            x2 += margin;
            y2 += margin;
            this.svg.setAttribute("viewBox", [x1, y1, x2 - x1, y2 - y1].join(" "));
            this.svg.style.left = x1 + "px";
            this.svg.style.top = y1 + "px";
            this.svg.setAttribute("width", x2 - x1);
            this.svg.setAttribute("height", y2 - y1);
        },

        bounds: function () {
            var x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity, _this = this;
            function add(x, y) {
                x1 = Math.min(x1, x);
                y1 = Math.min(y1, y);
                x2 = Math.max(x2, x);
                y2 = Math.max(y2, y);
            }
            if (!this.cards) {
                return null;
            }
            this.measure();
            this.cards.forEach(function (card, id) {
                var box = _this.box(id);
                add(box.x, box.y);
                add(box.x + box.w, box.y + box.h);
            });
            this.shapes.forEach(function (shape) {
                var pts = shape.tool === "arrow" ? _this.ends(shape) : shape.pts || [];
                for (var i = 0; i + 1 < pts.length; i += 2) {
                    add(pts[i], pts[i + 1]);
                }
                if (shape.tool === "text" && pts.length >= 2) {
                    var lines = String(shape.text || "").split("\n");
                    add(pts[0] + CHAR_WIDTH * Math.max.apply(null, lines.map(function (l) {
                        return l.length;
                    })), pts[1] + LINE_HEIGHT * lines.length);
                }
            });
            return x1 === Infinity ? null : {x: x1, y: y1, w: x2 - x1, h: y2 - y1};
        },

        // ------------------------------------------------------------ hits

        cardAt: function (x, y) {
            var found = null, _this = this;
            if (!this.cards) {
                return null;
            }
            this.cards.forEach(function (card, id) {
                var box = _this.box(id);
                if (x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h) {
                    found = id;
                }
            });
            return found;
        },

        shapeAt: function (x, y) {
            var _this = this, tolerance = HIT / this.view.z, found = null;
            if (!this.shapes) {
                return null;
            }
            this.shapes.forEach(function (shape, id) {
                var pts = shape.tool === "arrow" ? _this.ends(shape) : shape.pts || [], hit = false;
                if (shape.tool === "box" && pts.length === 4) {
                    hit = [[0, 1, 2, 1], [2, 1, 2, 3], [2, 3, 0, 3], [0, 3, 0, 1]].some(function (s) {
                        return distanceToSegment(x, y, pts[s[0]], pts[s[1]], pts[s[2]], pts[s[3]]) < tolerance;
                    });
                } else if (shape.tool === "text" && pts.length >= 2) {
                    var lines = String(shape.text || "").split("\n"),
                        width = CHAR_WIDTH * Math.max.apply(null, lines.map(function (l) {
                            return l.length;
                        }));
                    hit = x >= pts[0] - tolerance && x <= pts[0] + width + tolerance &&
                          y >= pts[1] - tolerance && y <= pts[1] + LINE_HEIGHT * lines.length + tolerance;
                } else {
                    for (var i = 0; i + 3 < pts.length; i += 2) {
                        if (distanceToSegment(x, y, pts[i], pts[i + 1], pts[i + 2], pts[i + 3]) < tolerance) {
                            hit = true;
                            break;
                        }
                    }
                }
                if (hit) {
                    found = id;
                }
            });
            return found;
        },

        select: function (selected) {
            this.selected = selected;
            this.render();
            if (selected && selected.type === "shape" && this.shapes) {
                var shape = this.shapes.get(selected.id);
                if (shape && shape.tool === "arrow") {
                    this.rel = shape.rel || "";
                    Array.prototype.forEach.call(this.kindRow.children, function (button) {
                        button.setAttribute("aria-pressed", button.getAttribute("data-rel") === this.rel);
                    }, this);
                    this.kindRow.hidden = false;
                    return;
                }
            }
            this.kindRow.hidden = this.tool !== "arrow";
        },

        // ---------------------------------------------------------- input

        bind: function () {
            var _this = this, element = this.element;
            element.addEventListener("pointerdown", function (event) {
                _this.down(event);
            });
            element.addEventListener("pointermove", function (event) {
                _this.move(event);
            });
            element.addEventListener("pointerup", function (event) {
                _this.up(event);
            });
            element.addEventListener("pointercancel", function (event) {
                _this.up(event, true);
            });
            element.addEventListener("dblclick", function (event) {
                _this.doubleClick(event);
            });
            element.addEventListener("wheel", function (event) {
                event.preventDefault();
                var p = _this.point(event);
                if (event.ctrlKey || event.metaKey) {
                    _this.zoomAt(Math.exp(-event.deltaY / 300), p.sx, p.sy);
                } else {
                    _this.view.x -= event.deltaX;
                    _this.view.y -= event.deltaY;
                    _this.applyView();
                    _this.keepView();
                }
            }, {passive: false});
            element.addEventListener("keydown", function (event) {
                _this.key(event);
            });
            // a document dragged from the list
            element.addEventListener("dragover", function (event) {
                if (Array.prototype.indexOf.call(event.dataTransfer.types, "application/x-klap-item") !== -1) {
                    event.preventDefault();
                    event.dataTransfer.dropEffect = "copy";
                }
            });
            element.addEventListener("drop", function (event) {
                var id = Number(event.dataTransfer.getData("application/x-klap-item"));
                if (id) {
                    event.preventDefault();
                    var p = _this.point(event);
                    _this.addDocCard(id, p.x - CARD_WIDTH / 2, p.y - 10);
                }
            });
        },

        down: function (event) {
            if (!this.cards || event.button > 0 || this.editor) {
                return;
            }
            var p = this.point(event), pointers = this.pointers;
            pointers[event.pointerId] = p;
            try {
                this.element.setPointerCapture(event.pointerId);
            } catch (e) {}
            this.element.focus({preventScroll: true});
            var ids = Object.keys(pointers);
            if (ids.length === 2) {
                // two fingers: pinch and move the board, whatever the tool
                this.cancelAction();
                var a = pointers[ids[0]], b = pointers[ids[1]];
                this.action = {type: "pinch", distance: Math.hypot(a.sx - b.sx, a.sy - b.sy) || 1,
                               mx: (a.sx + b.sx) / 2, my: (a.sy + b.sy) / 2};
                return;
            }
            if (ids.length > 2) {
                return;
            }
            event.preventDefault();
            var hand = event.target.closest && event.target.closest(".board-handle");
            if (hand) {
                var cardId = hand.getAttribute("data-card"), shapeId = hand.getAttribute("data-shape");
                if (cardId && this.cards.get(cardId)) {
                    var held = this.cards.get(cardId);
                    this.select({type: "card", id: cardId});
                    this.action = {type: "card", id: cardId, start: p, x: held.x, y: held.y,
                                   moved: false, byHand: true};
                } else if (shapeId && this.shapes.get(shapeId)) {
                    var shape = this.shapes.get(shapeId);
                    this.select({type: "shape", id: shapeId});
                    this.action = {type: "shape", id: shapeId, start: p,
                                   from: shape.pts.slice(), pts: shape.pts.slice()};
                }
                return;
            }
            var tool = this.tool, card = this.cardAt(p.x, p.y);
            if (tool === "select") {
                if (card) {
                    var value = this.cards.get(card);
                    this.select({type: "card", id: card});
                    this.action = {type: "card", id: card, start: p, x: value.x, y: value.y, moved: false};
                } else {
                    var shape = this.shapeAt(p.x, p.y);
                    this.select(shape ? {type: "shape", id: shape} : null);
                    this.action = {type: "pan", start: p, x: this.view.x, y: this.view.y};
                }
            } else if (tool === "arrow") {
                this.action = {type: "arrow", from: card, pts: [p.x, p.y, p.x, p.y]};
            } else if (tool === "line") {
                this.action = {type: "line", pts: [round(p.x), round(p.y)]};
            } else if (tool === "box") {
                this.action = {type: "box", pts: [p.x, p.y, p.x, p.y]};
            } else if (tool === "text") {
                this.action = null;
                var at = this.shapeAt(p.x, p.y), existing = at && this.shapes.get(at);
                if (existing && existing.tool === "text") {
                    this.editShape(at);
                } else {
                    this.editShape(null, p.x, p.y - 7);
                }
            } else if (tool === "erase") {
                this.action = {type: "erase"};
                this.eraseAt(p);
            }
            this.drawDraft();
        },

        move: function (event) {
            var pointers = this.pointers, action = this.action;
            if (!pointers[event.pointerId] || !action) {
                return;
            }
            var p = this.point(event);
            pointers[event.pointerId] = p;
            if (action.type === "pinch") {
                var ids = Object.keys(pointers);
                if (ids.length < 2) {
                    return;
                }
                var a = pointers[ids[0]], b = pointers[ids[1]],
                    distance = Math.hypot(a.sx - b.sx, a.sy - b.sy) || 1,
                    mx = (a.sx + b.sx) / 2, my = (a.sy + b.sy) / 2;
                this.view.x += mx - action.mx;
                this.view.y += my - action.my;
                this.zoomAt(distance / action.distance, mx, my);
                action.distance = distance;
                action.mx = mx;
                action.my = my;
                return;
            }
            if (action.type === "pan") {
                this.view.x = action.x + p.sx - action.start.sx;
                this.view.y = action.y + p.sy - action.start.sy;
                this.applyView();
                return;
            }
            if (action.type === "shape") {
                var sx = p.x - action.start.x, sy = p.y - action.start.y;
                action.pts = action.from.map(function (value, index) {
                    return round(value + (index % 2 ? sy : sx));
                });
                this.renderSoon();
                return;
            }
            if (action.type === "card") {
                var dx = p.x - action.start.x, dy = p.y - action.start.y;
                if (!action.moved && Math.hypot(dx, dy) * this.view.z < 4) {
                    return;
                }
                action.moved = true;
                this.moveCard(action.id, round(action.x + dx), round(action.y + dy), false);
                return;
            }
            if (action.type === "arrow" || action.type === "box") {
                action.pts[2] = p.x;
                action.pts[3] = p.y;
            } else if (action.type === "line") {
                var pts = action.pts, lx = pts[pts.length - 2], ly = pts[pts.length - 1];
                if (Math.hypot(p.x - lx, p.y - ly) * this.view.z >= 2) {
                    pts.push(round(p.x), round(p.y));
                }
            } else if (action.type === "erase") {
                this.eraseAt(p);
                return;
            }
            this.drawDraftSoon();
        },

        up: function (event, cancelled) {
            var action = this.action;
            delete this.pointers[event.pointerId];
            try {
                this.element.releasePointerCapture(event.pointerId);
            } catch (e) {}
            if (!action) {
                return;
            }
            if (action.type === "pinch") {
                if (!Object.keys(this.pointers).length) {
                    this.action = null;
                    this.keepView();
                }
                return;
            }
            this.action = null;
            if (cancelled) {
                this.drawDraft();
                return;
            }
            var p = this.point(event), tolerance = 6 / this.view.z;
            if (action.type === "pan") {
                this.keepView();
            } else if (action.type === "shape") {
                var moved = this.shapes.get(action.id);
                if (moved && action.pts.join() !== action.from.join()) {
                    this.setShape(action.id, Object.assign({}, moved, {pts: action.pts}));
                } else {
                    this.render();
                }
            } else if (action.type === "card") {
                if (action.moved) {
                    this.moveCard(action.id, round(action.x + p.x - action.start.x),
                                  round(action.y + p.y - action.start.y), true);
                } else if (!action.byHand) {
                    var card = this.cards.get(action.id);
                    if (card && card.kind === "doc") {
                        this.options.openItem(card.item);
                    }
                }
            } else if (action.type === "arrow") {
                var to = this.cardAt(p.x, p.y), pts = action.pts;
                if (to === action.from) {
                    to = null;
                }
                if ((action.from && to) || Math.hypot(pts[2] - pts[0], pts[3] - pts[1]) > tolerance * 2) {
                    this.setShape(newId(), {tool: "arrow", pts: pts.map(round), from: action.from || null,
                                            to: to || null, rel: this.rel, by: this.options.name()});
                }
            } else if (action.type === "line") {
                if (action.pts.length >= 4) {
                    this.setShape(newId(), {tool: "line", pts: simplify(action.pts, 0.8 / this.view.z),
                                            by: this.options.name()});
                }
            } else if (action.type === "box") {
                var b = action.pts;
                if (Math.abs(b[2] - b[0]) > tolerance && Math.abs(b[3] - b[1]) > tolerance) {
                    this.setShape(newId(), {tool: "box", pts: b.map(round), by: this.options.name()});
                }
            }
            this.drawDraft();
        },

        cancelAction: function () {
            this.action = null;
            this.drawDraft();
        },

        moveCard: function (id, x, y, last) {
            var card = this.cards.get(id), node = this.cardEls[id], now = Date.now();
            if (!card) {
                return;
            }
            if (node) {
                node.style.left = x + "px";
                node.style.top = y + "px";
            }
            // the others see the card move, a few times a second
            if (last || !this.movedAt || now - this.movedAt > 80) {
                this.movedAt = now;
                this.setCard(id, Object.assign({}, card, {x: x, y: y}));
            }
        },

        eraseAt: function (p) {
            var shape = this.shapeAt(p.x, p.y);
            if (shape) {
                this.remove({type: "shape", id: shape});
                return;
            }
            var card = this.cardAt(p.x, p.y);
            if (card) {
                this.remove({type: "card", id: card});
            }
        },

        drawDraftSoon: function () {
            var _this = this;
            if (this.draftFrame) {
                return;
            }
            this.draftFrame = requestAnimationFrame(function () {
                _this.draftFrame = null;
                _this.drawDraft();
            });
        },

        drawDraft: function () {
            var action = this.action;
            this.draft.textContent = "";
            if (action && action.type === "arrow") {
                this.drawShape(this.draft, {tool: "arrow", pts: action.pts, from: action.from, rel: this.rel});
            } else if (action && action.type === "line") {
                this.drawShape(this.draft, {tool: "line", pts: action.pts.length >= 4 ? action.pts
                                            : action.pts.concat(action.pts)});
            } else if (action && action.type === "box") {
                this.drawShape(this.draft, {tool: "box", pts: action.pts});
            }
            this.fitSvg();
        },

        doubleClick: function (event) {
            if (!this.cards || this.tool !== "select") {
                return;
            }
            var p = this.point(event), card = this.cardAt(p.x, p.y);
            if (card && this.cards.get(card).kind === "note") {
                this.editCard(card);
                return;
            }
            var shape = this.shapeAt(p.x, p.y);
            if (shape && this.shapes.get(shape).tool === "text") {
                this.editShape(shape);
            }
        },

        key: function (event) {
            if (this.editor || event.target !== this.element) {
                return;
            }
            var key = event.key.toLowerCase(), mod = event.ctrlKey || event.metaKey;
            if (mod && key === "z") {
                event.preventDefault();
                if (this.undo) {
                    if (event.shiftKey) {
                        this.undo.redo();
                    } else {
                        this.undo.undo();
                    }
                }
            } else if (mod && key === "y") {
                event.preventDefault();
                this.undo && this.undo.redo();
            } else if (!mod && KEYS[key]) {
                this.setTool(KEYS[key]);
            } else if ((key === "delete" || key === "backspace") && this.selected) {
                event.preventDefault();
                this.remove(this.selected);
            } else if (key === "escape") {
                this.cancelAction();
                this.select(null);
            }
        },

        // ---------------------------------------------------- new things

        addDocCard: function (item, x, y) {
            var found = null;
            if (!this.cards) {
                return;
            }
            this.cards.forEach(function (card, id) {
                if (card.kind === "doc" && card.item === item) {
                    found = id;
                }
            });
            var data = this.options.item(item), at = this.centre();
            if (found) {
                // already on the board: it moves to where it was dropped
                if (x !== undefined) {
                    this.setCard(found, Object.assign({}, this.cards.get(found), {x: round(x), y: round(y)}));
                }
                this.select({type: "card", id: found});
                return;
            }
            var id = newId();
            this.setCard(id, {kind: "doc", item: item, title: data ? data.title : "",
                              x: round(x === undefined ? at.x : x), y: round(y === undefined ? at.y : y)});
            this.select({type: "card", id: id});
        },

        addSessionDocs: function () {
            var _this = this, on = {}, docs = this.options.sessionDocs(), at = this.centre(), n = 0;
            if (!this.cards) {
                return;
            }
            this.cards.forEach(function (card) {
                if (card.kind === "doc") {
                    on[card.item] = true;
                }
            });
            docs = docs.filter(function (item) {
                return !on[item.id];
            });
            if (!docs.length) {
                this.options.notify(gettext("All documents of this session are on the board."));
                return;
            }
            this.change(function () {
                docs.forEach(function (item) {
                    _this.cards.set(newId(), {kind: "doc", item: item.id, title: item.title,
                        x: round(at.x + (n % 3) * (CARD_WIDTH + 40) - CARD_WIDTH),
                        y: round(at.y + Math.floor(n / 3) * 90)});
                    n++;
                });
            });
        },

        // a date: the words of the chosen card are its title
        planDate: function () {
            var card = this.selected && this.selected.type === "card" && this.cards &&
                       this.cards.get(this.selected.id), title = "";
            if (card) {
                var item = card.kind === "doc" && this.options.item(card.item);
                title = card.kind === "doc" ? (item ? item.title : card.title) : card.text;
            }
            if (this.options.planDate) {
                this.options.planDate(title || "");
            }
        },

        addNoteCard: function (given) {
            if (!this.cards) {
                return;
            }
            var text = (typeof given === "string" ? given
                        : this.options.selectedNotes() || "").trim().slice(0, 1000),
                at = this.centre(), id = newId();
            if (text) {
                var card = {kind: "note", text: text, x: round(at.x), y: round(at.y)};
                if (typeof given !== "string") {
                    card.from = "notes";
                }
                this.setCard(id, card);
                this.select({type: "card", id: id});
            } else {
                this.setCard(id, {kind: "note", text: "", x: round(at.x), y: round(at.y)});
                this.render();
                this.editCard(id, true);
            }
        },

        // ------------------------------------------------------- editing

        // a textarea over the card or the words, in screen pixels
        openEditor: function (x, y, width, value, done) {
            var _this = this, view = this.view, editor = this.editor = el("textarea", "board-editor");
            editor.value = value || "";
            editor.style.left = (view.x + x * view.z) + "px";
            editor.style.top = (view.y + y * view.z) + "px";
            editor.style.width = Math.max(120, width * view.z) + "px";
            editor.style.fontSize = Math.max(11, 15 * view.z) + "px";
            editor.setAttribute("aria-label", gettext("the words; Ctrl+Enter or a click outside keeps them, Escape cancels"));
            editor.placeholder = gettext("a few words");
            var finished = false;
            function finish(keep) {
                if (finished) {
                    return;
                }
                finished = true;
                _this.editor = null;
                editor.remove();
                done(keep ? editor.value.replace(/\s+$/, "").slice(0, 1000) : null);
                _this.element.focus({preventScroll: true});
            }
            editor.addEventListener("keydown", function (event) {
                event.stopPropagation();
                if (event.key === "Escape") {
                    finish(false);
                } else if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
                    finish(true);
                }
            });
            editor.addEventListener("blur", function () {
                finish(true);
            });
            editor.addEventListener("pointerdown", function (event) {
                event.stopPropagation();
            });
            this.cancelEdit = function () {
                finish(false);
            };
            this.element.appendChild(editor);
            editor.focus();
        },

        cancelEdit: function () {},

        editCard: function (id, fresh) {
            var _this = this, card = this.cards.get(id), box = this.box(id);
            this.openEditor(box.x, box.y, box.w, card.text, function (text) {
                var now = _this.cards && _this.cards.get(id);
                if (!now) {
                    return;
                }
                if (text === null) {
                    if (fresh) {
                        _this.remove({type: "card", id: id});
                    }
                } else if (!text.trim()) {
                    _this.remove({type: "card", id: id});
                } else if (text !== now.text) {
                    _this.setCard(id, Object.assign({}, now, {text: text}));
                }
            });
        },

        editShape: function (id, x, y) {
            var _this = this, shape = id && this.shapes.get(id);
            if (shape) {
                x = shape.pts[0];
                y = shape.pts[1];
            }
            this.openEditor(x, y, CARD_WIDTH, shape ? shape.text : "", function (text) {
                if (!_this.shapes || text === null) {
                    return;
                }
                if (!text.trim()) {
                    if (id) {
                        _this.remove({type: "shape", id: id});
                    }
                    return;
                }
                if (id) {
                    var now = _this.shapes.get(id);
                    if (now && now.text !== text) {
                        _this.setShape(id, Object.assign({}, now, {text: text}));
                    }
                } else {
                    _this.setShape(newId(), {tool: "text", pts: [round(x), round(y)], text: text,
                                             by: _this.options.name()});
                }
            });
        }
    };

    Board.wrap = wrap;
    Board.simplify = simplify;
    assembly.Board = Board;
})(window.arguman = window.arguman || {});
