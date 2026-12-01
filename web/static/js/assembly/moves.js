// What you can do next in the notes, as on the claim map: one button for
// each way to answer (because, but, however...), with the same help texts,
// and one line that suggests a next step from what the notes have now.
//
//   var moves = new arguman.assembly.NoteMoves({
//       relations: config.relations,   // [{class, label, help}]
//       row: element, next: element, aid: element, view: element,
//       textarea: element,
//       insert: function (text) {},    // a new line at the caret
//       openItem: function (id) {}, openBoard: function () {}
//   });
//   moves.update({text, docs, minutes, boardEmpty, session});

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var AIDS_FOR = 2500, SUMMARY_AFTER = 45;  // minutes

    function escapeRegExp(text) {
        return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }

    // the lines of the notes that are not only a link to a document
    function ownLines(text) {
        return text.split("\n").filter(function (line) {
            var bare = line.replace(/^\s*[-*]\s*/, "").trim();
            return bare && !/^\[[^\]\n]*\]\(#doc-\d+\)$/.test(bare);
        });
    }

    // does a line start with this label ("but:", "- but ...")?
    function startsWith(line, label) {
        return new RegExp("^\\s*(?:[-*]\\s*)?" + escapeRegExp(label) + "(?:\\s|:|$)", "i")
            .test(line);
    }

    // The first rule that applies, or the last one. Pure, so it can be
    // tested: state = {text, labels: {because, but, opposition, semantic,
    // summary}, docs: [{id, title, relation}], minutes, boardEmpty, skip}.
    function nextStep(state) {
        var labels = state.labels, lines = ownLines(state.text || ""),
            skip = state.skip || {}, rules = [];

        function has(label) {
            return lines.some(function (line) {
                return startsWith(line, label);
            });
        }

        rules.push(function () {
            return !lines.length && {id: "start",
                text: gettext("write what this meeting is for"),
                action: "focus"};
        });
        rules.push(function () {
            return !has(labels.because) && {id: "because",
                text: gettext("give a reason for it"),
                action: "insert", insert: labels.because + ": "};
        });
        rules.push(function () {
            return !has(labels.but) && !has(labels.opposition) && {id: "but",
                text: gettext("nobody wrote a \"but\" yet. What speaks against it?"),
                action: "insert", insert: labels.but + ": "};
        });
        rules.push(function () {
            var doc = (state.docs || []).filter(function (item) {
                return !item.relation && !skip["doc-" + item.id];
            })[0];
            return doc && {id: "doc-" + doc.id,
                text: interpolate(gettext("\"%(title)s\" has no role yet: what does it do for the notes?"),
                                  {title: doc.title}, true),
                action: "open", item: doc.id};
        });
        rules.push(function () {
            // a question with no line under it
            var all = (state.text || "").split("\n");
            for (var i = 0; i < all.length; i++) {
                if (startsWith(all[i], labels.semantic) &&
                    !(all[i + 1] || "").trim()) {
                    return {id: "question-" + i,
                        text: gettext("a question is open: who answers it?"),
                        action: "answer", line: i};
                }
            }
            return null;
        });
        rules.push(function () {
            return state.minutes > SUMMARY_AFTER && !has(labels.summary) && {id: "summary",
                text: gettext("sum up what you agree on"),
                action: "insert", insert: labels.summary + ": "};
        });
        rules.push(function () {
            return state.boardEmpty && (state.docs || []).length >= 2 && {id: "board",
                text: gettext("connect the documents on the board"),
                action: "board"};
        });

        for (var i = 0; i < rules.length; i++) {
            var step = rules[i]();
            if (step && !skip[step.id]) {
                return step;
            }
        }
        if (state.notHeard && state.notHeard.length) {
            return {id: "ask", text: interpolate(
                gettext("not heard yet: %(names)s. Ask them what they think."),
                {names: state.notHeard.slice(0, 4).join(", ")}, true), action: null};
        }
        return {id: "ask", text: gettext("ask someone who has not written yet"),
                action: null};
    }

    function NoteMoves(options) {
        this.options = options;
        this.labels = this.labelsFrom(options.relations);
        this.session = null;
        this.build();
        this.bindAids();
    }

    NoteMoves.prototype = {
        labelsFrom: function (relations) {
            var by = {};
            relations.forEach(function (relation) {
                by[relation["class"]] = relation.label;
            });
            return {
                because: by.because || gettext("because"),
                but: by.but || gettext("but"),
                opposition: by.opposition || gettext("on the contrary"),
                semantic: by.semantic || gettext("what do we mean by"),
                summary: gettext("we agree on")
            };
        },

        build: function () {
            var _this = this, row = this.options.row;
            row.textContent = "";
            this.options.relations.forEach(function (relation) {
                var button = document.createElement("button");
                button.type = "button";
                button.className = "instrument t-" + relation["class"];
                button.textContent = relation.label + " …";
                button.title = relation.help;
                button.addEventListener("click", function () {
                    _this.answer(relation);
                });
                row.appendChild(button);
            });
            if (this.options.planDate) {
                // a date: a meeting of the space, and a line in the notes
                var date = document.createElement("button"), textarea = this.options.textarea;
                date.type = "button";
                date.className = "instrument t-source pad-date";
                date.textContent = gettext("date") + " …";
                date.title = gettext("Plan a meeting: it goes in the notes, in the calendar of this space, and in your Google Calendar or another calendar.");
                date.addEventListener("click", function () {
                    var selected = textarea.value.slice(textarea.selectionStart, textarea.selectionEnd);
                    _this.options.planDate(selected);
                });
                row.appendChild(date);
            }
        },

        // a new line that starts with the label; a question takes the
        // selected word
        answer: function (relation) {
            var textarea = this.options.textarea;
            if (textarea.disabled) {
                return;
            }
            if (relation["class"] === "semantic") {
                var word = textarea.value.slice(textarea.selectionStart, textarea.selectionEnd).trim();
                if (!word || word.length > 60 || /\n/.test(word)) {
                    this.say(gettext("Select a word in the notes first. Then ask what it means."));
                    textarea.focus();
                    return;
                }
                textarea.setSelectionRange(textarea.selectionEnd, textarea.selectionEnd);
                this.options.insert(relation.label + " \"" + word + "\"? ");
                return;
            }
            this.options.insert(relation.label + ": ");
        },

        say: function (text) {
            var aid = this.options.aid;
            aid.textContent = text;
            aid.classList.add("is-said");
            clearTimeout(this.sayTimer);
            this.sayTimer = setTimeout(function () {
                aid.classList.remove("is-said");
                aid.textContent = gettext("answer with :: everyone here sees you type");
            }, 4000);
        },

        // the help shows while the pointer moves over the notes, or while
        // someone types in them, as on the claim map
        bindAids: function () {
            var view = this.options.view, timer = null;
            function wake() {
                view.classList.add("aids-on");
                clearTimeout(timer);
                timer = setTimeout(function () {
                    view.classList.remove("aids-on");
                }, AIDS_FOR);
            }
            view.addEventListener("pointermove", wake);
            view.addEventListener("focusin", wake);
            view.addEventListener("keydown", wake);
            if (!window.matchMedia || !window.matchMedia("(hover: hover)").matches) {
                view.classList.add("aids-always");
            }
            this.options.aid.textContent = gettext("answer with :: everyone here sees you type");
        },

        skipped: function () {
            try {
                return JSON.parse(sessionStorage.getItem("klap.notes.skip." + this.session)) || {};
            } catch (e) {
                return {};
            }
        },

        skip: function (id) {
            var skip = this.skipped();
            skip[id] = true;
            try {
                sessionStorage.setItem("klap.notes.skip." + this.session, JSON.stringify(skip));
            } catch (e) {}
            this.skipNow = skip;
            this.update(this.last);
        },

        update: function (state) {
            var _this = this, next = this.options.next;
            this.last = state;
            if (!state || !state.session) {
                next.hidden = true;
                return;
            }
            if (state.session !== this.session) {
                this.session = state.session;
                this.skipNow = null;
            }
            var step = nextStep({
                text: state.text, labels: this.labels, docs: state.docs,
                minutes: state.minutes, boardEmpty: state.boardEmpty,
                notHeard: state.notHeard,
                skip: this.skipNow || this.skipped()
            });
            var key = JSON.stringify(step);
            if (key === this.shownKey && !next.hidden) {
                return;
            }
            this.shownKey = key;
            next.textContent = "";
            next.hidden = false;
            var head = document.createElement("span");
            head.className = "pad-next-head";
            head.textContent = "// " + gettext("next") + " :: ";
            next.appendChild(head);
            next.appendChild(document.createTextNode(step.text + " "));
            if (step.action) {
                var go = document.createElement("button");
                go.type = "button";
                go.className = "link";
                go.textContent = {
                    focus: gettext("write"), insert: gettext("write"),
                    open: gettext("open it"), answer: gettext("answer"),
                    board: gettext("open the board")
                }[step.action];
                go.addEventListener("click", function () {
                    _this.act(step);
                });
                next.appendChild(go);
            }
            if (step.id !== "ask") {
                var later = document.createElement("button");
                later.type = "button";
                later.className = "link pad-next-skip";
                later.textContent = gettext("not now");
                later.title = gettext("Hide this suggestion for this session, in this browser.");
                later.addEventListener("click", function () {
                    _this.skip(step.id);
                });
                next.appendChild(document.createTextNode(" "));
                next.appendChild(later);
            }
        },

        act: function (step) {
            var options = this.options, textarea = options.textarea;
            if (step.action === "focus") {
                textarea.focus();
            } else if (step.action === "insert") {
                options.insert(step.insert);
            } else if (step.action === "open") {
                options.openItem(step.item);
            } else if (step.action === "board") {
                options.openBoard();
            } else if (step.action === "answer") {
                var lines = textarea.value.split("\n"), at = 0;
                for (var i = 0; i <= step.line && i < lines.length; i++) {
                    at += lines[i].length + (i < step.line ? 1 : 0);
                }
                textarea.focus();
                textarea.setSelectionRange(at, at);
                options.insert("");
            }
        }
    };

    NoteMoves.nextStep = nextStep;
    NoteMoves.startsWith = startsWith;
    assembly.NoteMoves = NoteMoves;
})(window.arguman = window.arguman || {});
