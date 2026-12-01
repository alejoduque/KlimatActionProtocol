// The notes are the claim: one editor with the claim of the space on top,
// the notes under it, and each reason of the claim as a block, with its own
// notes under it. A line that starts with a type ("but: ...", or a button
// above the notes) becomes a reason when Enter is pressed.
//
// - Reasons are rows on the server (premises/reasons.py): they save through
//   the API. The author (or a keeper) changes a reason; anyone else makes a
//   proposal that waits under the reason.
// - The notes are texts of the Yjs doc of the session (pad.js): "notes"
//   under the claim, "notes:<id>" under each reason.
// - Pages hear about changes through the room of the space ("reasons") and
//   the room of the claim map ("changed"), and look again every minute.

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var SAVE_AFTER = 1200, LOOK_EVERY = 60000;

    // the English words also work in every language
    var ENGLISH = {
        but: "but", because: "because", however: "however",
        continuation: "and so", opposition: "on the contrary",
        reformulation: "in other words", semantic: "what do we mean by",
        speculation: "what if"
    };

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

    function escapeRegExp(text) {
        return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    }

    // "but: text" -> {class, text}; "what do we mean by "word"? text" ->
    // {class: "semantic", anchor: "word", text}; anything else -> null
    function parseTypedLine(line, relations) {
        var bare = line.replace(/^\s*(?:[-*]\s+)?/, ""), found = null;
        var labels = [];
        relations.forEach(function (relation) {
            labels.push({relation: relation, label: relation.label});
            if (ENGLISH[relation["class"]] && ENGLISH[relation["class"]] !== relation.label) {
                labels.push({relation: relation, label: ENGLISH[relation["class"]]});
            }
        });
        labels.sort(function (a, b) {
            return b.label.length - a.label.length;
        });
        labels.some(function (entry) {
            var label = escapeRegExp(entry.label), match;
            if (entry.relation["class"] === "semantic") {
                match = new RegExp("^" + label + "\\s*:?\\s*[\"“«]([^\"”»]+)[\"”»]\\s*\\??\\s*(.*)$", "i").exec(bare);
                if (match) {
                    found = {relation: entry.relation, anchor: match[1].trim(),
                             text: match[2].trim() || entry.label + " \"" + match[1].trim() + "\"?"};
                    return true;
                }
                return false;
            }
            match = new RegExp("^" + label + "\\s*:\\s*(\\S.*)$", "i").exec(bare);
            if (match) {
                found = {relation: entry.relation, text: match[1].trim()};
                return true;
            }
            return false;
        });
        return found;
    }

    // where a new reason goes, from the notes it was typed in
    function placement(owner, reasons) {
        if (!owner) {
            return {parent: null, first: true};  // right under the claim
        }
        var reason = reasons.filter(function (r) {
            return r.id === owner;
        })[0];
        if (!reason) {
            return {parent: null};
        }
        if (reason.hasChildren) {
            return {parent: reason.id, first: true};
        }
        return {parent: reason.parent, after: reason.id};
    }

    function autosize(textarea) {
        textarea.style.height = "auto";
        textarea.style.height = Math.max(textarea.scrollHeight, 24) + "px";
    }

    function Outline(options) {
        this.options = options;
        this.config = options.config;
        this.space = options.space;
        this.pad = options.pad;
        this.head = options.head;
        this.list = options.list;
        this.orphansEl = options.orphans;
        this.main = options.main;           // the textarea of "notes"
        this.claim = null;
        this.reasons = [];
        this.marks = {};
        this.revision = null;
        this.blocks = {};
        this.orphans = {};
        this.open = {comments: {}, history: {}, types: {}};
        this.active = this.main;
        this.bind();
    }

    Outline.prototype = {
        // ---------------------------------------------------------- setup

        bind: function () {
            var _this = this;
            this.bindSlot(this.main, null);
            this.main.addEventListener("input", function () {
                autosize(_this.main);
            });
            this.main.addEventListener("klap:render", function () {
                autosize(_this.main);
            });
            this.options.room.on("reasons", function () {
                _this.refreshSoon();
            });
            setInterval(function () {
                if (!document.hidden) {
                    _this.refresh();
                }
            }, LOOK_EVERY);
            document.addEventListener("visibilitychange", function () {
                if (!document.hidden) {
                    _this.refresh();
                }
            });
            if (this.config.claim) {
                this.listen(this.config.claim.room);
            }
            this.refresh();
        },

        // the room of the claim map: hear its changes, and tell it ours
        listen: function (room) {
            var _this = this;
            if (this.listener || !assembly.Room) {
                return;
            }
            this.listener = new assembly.Room({
                room: room, wsUrl: this.config.wsUrl, listen: true
            });
            this.listener.on("changed", function () {
                _this.refreshSoon();
            });
            this.listener.connect();
        },

        announce: function (id) {
            this.options.room.broadcast("reasons", {rev: this.revision});
            if (this.listener) {
                this.listener.broadcast("changed", {id: id || null});
            }
        },

        anonymous: function () {
            try {
                return localStorage.getItem("klap.space.anonymous." + this.config.room) === "1";
            } catch (e) {
                return false;
            }
        },

        setAnonymous: function (on) {
            try {
                if (on) {
                    localStorage.setItem("klap.space.anonymous." + this.config.room, "1");
                } else {
                    localStorage.removeItem("klap.space.anonymous." + this.config.room);
                }
            } catch (e) {}
        },

        // ----------------------------------------------------- the server

        url: function (action, id) {
            return this.config.urls.reason.replace("{action}", action).replace("{id}", id);
        },

        send: function (url, data) {
            data = data || {};
            data.session = this.space.sessionId || null;
            data.name = this.space.name;
            return fetch(url, {
                method: "POST",
                credentials: "same-origin",
                headers: {"Content-Type": "application/json",
                          "X-CSRFToken": this.config.csrfToken},
                body: JSON.stringify(data)
            }).then(function (response) {
                return response.json().catch(function () {
                    return {};
                }).then(function (body) {
                    if (!response.ok) {
                        var problem = new Error(body.error || gettext("That did not work."));
                        problem.status = response.status;
                        throw problem;
                    }
                    return body;
                });
            }, function () {
                throw new Error(gettext("The connection failed."));
            });
        },

        // after a change here: show it, and tell the others
        done: function (body, id) {
            if (body && typeof body.revision === "number") {
                this.revision = null;  // look again, whatever the number
            }
            var _this = this;
            return this.refresh(true).then(function () {
                _this.announce(id);
            });
        },

        refreshSoon: function () {
            var _this = this;
            clearTimeout(this.soon);
            this.soon = setTimeout(function () {
                _this.refresh();
            }, 250);
        },

        refresh: function (force) {
            var _this = this, url = this.config.urls.claim, params = [];
            if (this.revision !== null && !force) {
                params.push("rev=" + this.revision);
            }
            if (this.space.sessionId) {
                params.push("session=" + this.space.sessionId);
            }
            if (this.loading) {
                this.again = true;
                return this.loading;
            }
            this.loading = fetch(url + (params.length ? "?" + params.join("&") : ""), {
                credentials: "same-origin"
            }).then(function (response) {
                return response.json();
            }).then(function (data) {
                _this.loading = null;
                if (!data.same) {
                    _this.show(data);
                }
                if (_this.again) {
                    _this.again = false;
                    return _this.refresh(true);
                }
            }).catch(function () {
                _this.loading = null;
            });
            return this.loading;
        },

        sessionChanged: function () {
            this.revision = null;
            this.rebindSlots();
            this.refresh(true);
        },

        // ------------------------------------------------------- showing

        show: function (data) {
            this.claim = data.claim;
            this.reasons = data.reasons || [];
            this.marks = data.marks || {};
            this.revision = data.claim ? data.claim.revision : null;
            if (data.claim && !this.listener) {
                this.listen("klap:" + data.claim.slug);
            }
            this.renderHead();
            this.renderReasons();
            this.renderOrphans();
            if (this.options.onChange) {
                this.options.onChange();
            }
        },

        renderHead: function () {
            var _this = this, head = this.head, claim = this.claim;
            if (this.editingHead && head.contains(document.activeElement)) {
                return;  // the words being changed stay as they are
            }
            head.textContent = "";
            if (!claim || this.choosing) {
                head.appendChild(this.claimForm());
                return;
            }
            var title;
            if (claim.mayEdit) {
                title = el("textarea", "claim-title");
                title.rows = 1;
                title.maxLength = 255;
                title.value = claim.title;
                title.setAttribute("aria-label", gettext("the claim"));
                title.addEventListener("focus", function () {
                    _this.editingHead = true;
                });
                title.addEventListener("keydown", function (event) {
                    if (event.key === "Enter") {
                        event.preventDefault();
                        title.blur();
                    }
                });
                title.addEventListener("blur", function () {
                    _this.editingHead = false;
                    if (title.value.trim() && title.value.trim() !== claim.title) {
                        _this.editClaim({title: title.value.trim()});
                    }
                });
                title.addEventListener("input", function () {
                    autosize(title);
                });
                setTimeout(function () {
                    autosize(title);
                });
            } else {
                title = el("h2", "claim-title", claim.title);
            }
            head.appendChild(title);
            if (claim.description) {
                head.appendChild(el("p", "claim-description", claim.description));
            }
            var line = el("p", "claim-line doc-meta");
            line.appendChild(document.createTextNode(gettext("Reasons are public on the claim map") + " ("));
            var map = el("a", null, gettext("open it"));
            map.href = claim.url;
            map.target = "_blank";
            map.rel = "noopener";
            line.appendChild(map);
            line.appendChild(document.createTextNode("). " + gettext("Plain notes stay in this space.") + " :: "));
            var nameless = el("label", "claim-anonymous"), box = el("input");
            box.type = "checkbox";
            box.checked = this.anonymous();
            box.addEventListener("change", function () {
                _this.setAnonymous(box.checked);
            });
            nameless.appendChild(box);
            nameless.appendChild(document.createTextNode(" " + gettext("write without my name")));
            nameless.title = gettext("Others see \"someone\". KLAP keeps who wrote it, only to stop abuse.");
            line.appendChild(nameless);
            if (claim.mayChange) {
                line.appendChild(document.createTextNode(" :: "));
                var change = button("link", gettext("another claim"));
                change.addEventListener("click", function () {
                    _this.choosing = true;
                    _this.renderHead();
                });
                line.appendChild(change);
            }
            line.appendChild(document.createTextNode(" :: "));
            var copy = button("link", gettext("copy all as text"),
                              gettext("The claim, the reasons and the notes, as plain text."));
            copy.addEventListener("click", function () {
                var text = _this.renderText();
                (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject())
                    .then(function () {
                        _this.space.notify(gettext("Copied."));
                    }).catch(function () {});
            });
            line.appendChild(copy);
            head.appendChild(line);
        },

        claimForm: function () {
            var _this = this, form = el("form", "claim-form");
            form.appendChild(el("p", "claim-ask", gettext("What is this space about? Write it as one sentence: it becomes the claim, and the reasons in the notes answer it.")));
            var title = el("input");
            title.name = "title";
            title.maxLength = 255;
            title.value = this.claim ? "" : (this.options.spaceName() || "");
            title.setAttribute("aria-label", gettext("the claim"));
            form.appendChild(title);
            var make = button(null, gettext("make it the claim"));
            make.type = "submit";
            form.appendChild(make);
            form.appendChild(el("p", "doc-meta", gettext("or use a claim of KLAP: paste its address")));
            var address = el("input");
            address.name = "url";
            address.placeholder = "https://…";
            address.setAttribute("aria-label", gettext("the address of a claim"));
            form.appendChild(address);
            var use = button("link", gettext("use this claim"));
            form.appendChild(use);
            if (this.claim) {
                var cancel = button("link", gettext("cancel"));
                cancel.addEventListener("click", function () {
                    _this.choosing = false;
                    _this.renderHead();
                });
                form.appendChild(cancel);
            }
            function choose(data) {
                if (!_this.space.requireName()) {
                    return;
                }
                _this.send(_this.config.urls.claim, data).then(function (body) {
                    _this.choosing = false;
                    if (_this.listener && body.claim && _this.claim &&
                            body.claim.slug !== _this.claim.slug) {
                        _this.listener.close();
                        _this.listener = null;
                    }
                    _this.show(body);
                    _this.space.announce("state");
                    _this.announce();
                }).catch(function (error) {
                    _this.space.notify(error.message);
                });
            }
            form.addEventListener("submit", function (event) {
                event.preventDefault();
                choose({title: title.value});
            });
            use.addEventListener("click", function () {
                choose({url: address.value});
            });
            return form;
        },

        editClaim: function (data) {
            var _this = this;
            this.send(this.config.urls.claimEdit, data).then(function (body) {
                _this.show(body);
                _this.announce();
            }).catch(function (error) {
                _this.space.notify(error.message);
                _this.refresh(true);
            });
        },

        // the blocks, in order; a block that has the focus is not rebuilt
        renderReasons: function () {
            var _this = this, list = this.list, seen = {};
            this.list.classList.toggle("is-empty", !this.reasons.length);
            this.reasons.forEach(function (reason, index) {
                seen[reason.id] = true;
                var block = _this.blocks[reason.id];
                if (!block) {
                    block = _this.blocks[reason.id] = _this.makeBlock(reason);
                }
                _this.fillBlock(block, reason);
                var wanted = list.children[index];
                if (wanted !== block.el) {
                    list.insertBefore(block.el, wanted || null);
                }
            });
            Object.keys(this.blocks).forEach(function (id) {
                if (!seen[id]) {
                    var block = _this.blocks[id];
                    if (block.binding) {
                        block.binding.destroy();
                    }
                    block.el.remove();
                    delete _this.blocks[id];
                }
            });
        },

        makeBlock: function (reason) {
            var _this = this, block = {id: reason.id, el: el("div", "reason-block")};
            block.el.setAttribute("data-id", reason.id);
            block.el.setAttribute("role", "group");
            var line = el("div", "reason-line");
            block.type = button("reason-type link");
            block.type.addEventListener("click", function () {
                _this.toggle("types", reason.id);
            });
            line.appendChild(block.type);
            block.text = el("textarea", "reason-text");
            block.text.rows = 1;
            block.text.maxLength = this.config.maxLength || 300;
            block.text.addEventListener("input", function () {
                autosize(block.text);
                block.dirty = block.text.value !== block.data.text;
                _this.renderState(block);
            });
            block.text.addEventListener("focus", function () {
                _this.focused = block.id;
            });
            block.text.addEventListener("blur", function () {
                _this.focused = null;
                if (block.dirty && !block.skipSave) {
                    _this.saveText(block);
                }
                block.skipSave = false;
            });
            block.text.addEventListener("keydown", function (event) {
                _this.reasonKey(event, block);
            });
            line.appendChild(block.text);
            block.el.appendChild(line);
            block.types = el("div", "instruments reason-types");
            block.types.hidden = true;
            block.el.appendChild(block.types);
            block.state = el("p", "reason-state");
            block.state.setAttribute("aria-live", "polite");
            block.el.appendChild(block.state);
            block.meta = el("div", "reason-meta");
            block.el.appendChild(block.meta);
            block.proposals = el("div", "reason-proposals");
            block.el.appendChild(block.proposals);
            block.comments = el("div", "reason-comments");
            block.comments.hidden = true;
            block.el.appendChild(block.comments);
            block.history = el("div", "reason-history");
            block.history.hidden = true;
            block.el.appendChild(block.history);
            block.slot = el("textarea", "reason-slot");
            block.slot.rows = 1;
            block.slot.placeholder = gettext("notes…");
            block.slot.setAttribute("aria-label", gettext("notes under this reason"));
            block.slot.addEventListener("input", function () {
                autosize(block.slot);
            });
            block.slot.addEventListener("klap:render", function () {
                autosize(block.slot);
            });
            block.el.appendChild(block.slot);
            this.bindSlot(block.slot, reason.id);
            block.binding = this.pad.bindSlot("notes:" + reason.id, block.slot);
            block.slot.hidden = !block.binding;
            setTimeout(function () {
                autosize(block.slot);
            });
            return block;
        },

        fillBlock: function (block, reason) {
            var _this = this, old = block.data;
            block.data = reason;
            var node = block.el, relation = reason["class"] || "source";
            node.className = "reason-block t-" + relation + (reason.mayEdit ? "" : " is-theirs");
            node.style.setProperty("--depth", reason.depth);
            node.setAttribute("aria-label", reason.label + " :: " + reason.author.name + " :: " + reason.text);
            block.type.textContent = reason.label;
            block.type.title = gettext("What this reason does. Click to change it.");
            // the words: unless the person is changing them right now
            if (document.activeElement !== block.text || !block.dirty) {
                if (block.text.value !== reason.text) {
                    block.text.value = reason.text;
                }
                block.dirty = false;
            } else if (old && old.version !== reason.version) {
                block.changedElsewhere = true;
            }
            block.text.setAttribute("aria-label", reason.label + " :: " + gettext("reason"));
            setTimeout(function () {
                autosize(block.text);
            });
            this.renderState(block);
            this.renderTypes(block);
            this.renderMeta(block);
            this.renderProposals(block);
            this.renderComments(block);
            if (this.open.history[reason.id]) {
                this.loadHistory(block);
            }
        },

        renderState: function (block) {
            var _this = this, state = block.state, reason = block.data;
            state.textContent = "";
            if (block.changedElsewhere) {
                state.appendChild(document.createTextNode(gettext("Someone changed this reason meanwhile.") + " "));
                var theirs = button("link", gettext("take theirs"));
                theirs.addEventListener("click", function () {
                    block.changedElsewhere = false;
                    block.dirty = false;
                    block.text.value = reason.text;
                    _this.renderState(block);
                });
                var mine = button("link", gettext("keep mine"));
                mine.addEventListener("click", function () {
                    block.changedElsewhere = false;
                    _this.saveText(block);
                });
                state.appendChild(theirs);
                state.appendChild(document.createTextNode(" :: "));
                state.appendChild(mine);
            } else if (block.dirty && !reason.mayEdit) {
                state.textContent = gettext("your proposal :: Enter proposes it to the author, Escape drops it");
            } else if (block.dirty) {
                state.textContent = gettext("not saved yet :: Enter saves");
            } else if (block.message) {
                state.textContent = block.message;
            }
            state.hidden = !state.textContent;
        },

        renderTypes: function (block) {
            var _this = this, row = block.types, reason = block.data;
            row.hidden = !this.open.types[reason.id];
            if (row.hidden) {
                return;
            }
            row.textContent = "";
            this.config.relations.forEach(function (relation) {
                if (relation["class"] === "semantic" && reason["class"] !== "semantic") {
                    return;  // a question needs its word: write it as a new line
                }
                var choice = button("instrument t-" + relation["class"], relation.label, relation.help);
                choice.setAttribute("aria-pressed", relation["class"] === reason["class"]);
                choice.addEventListener("click", function () {
                    _this.open.types[reason.id] = false;
                    if (relation["class"] !== reason["class"]) {
                        _this.change(block, {premise_type: relation.type});
                    } else {
                        _this.renderTypes(block);
                    }
                });
                row.appendChild(choice);
            });
        },

        renderMeta: function (block) {
            var _this = this, meta = block.meta, reason = block.data,
                marks = this.marks[String(reason.id)] || [];
            meta.textContent = "";
            meta.appendChild(el("span", "reason-author", "— " + reason.author.name +
                                (reason.author.anonymous && reason.author.id ? " (" + gettext("without name for others") + ")" : "")));
            if (marks.indexOf("added") !== -1) {
                meta.appendChild(el("span", "reason-mark", gettext("new in this session")));
            } else if (marks.indexOf("changed") !== -1) {
                meta.appendChild(el("span", "reason-mark", gettext("changed in this session")));
            }
            var signals = el("span", "reason-signals");
            [["agree", gettext("agree"), gettext("I agree, or I can live with it.")],
             ["unsure", gettext("unsure"), gettext("I am not sure yet.")],
             ["object", gettext("object"), gettext("I object: this does not work for me.")]
            ].forEach(function (signal) {
                var pressed = reason.signals.mine === signal[0],
                    b = button("signal", signal[1] + " " + reason.signals[signal[0]], signal[2]);
                b.setAttribute("aria-pressed", pressed);
                b.addEventListener("click", function () {
                    _this.act("signal", reason.id, {kind: pressed ? null : signal[0]}, block);
                });
                signals.appendChild(b);
            });
            meta.appendChild(signals);
            var comments = button("link", reason.comments.length
                ? interpolate(ngettext("%(count)s comment", "%(count)s comments", reason.comments.length),
                              {count: reason.comments.length}, true)
                : gettext("comment"));
            comments.setAttribute("aria-expanded", !!this.open.comments[reason.id]);
            comments.addEventListener("click", function () {
                _this.toggle("comments", reason.id);
            });
            meta.appendChild(comments);
            if (reason.revisions) {
                var history = button("link", gettext("history"));
                history.setAttribute("aria-expanded", !!this.open.history[reason.id]);
                history.addEventListener("click", function () {
                    _this.toggle("history", reason.id);
                });
                meta.appendChild(history);
            }
            var remove = button("link", reason.mayEdit ? gettext("remove") : gettext("propose to remove"));
            remove.addEventListener("click", function () {
                if (reason.hasChildren) {
                    _this.say(block, gettext("This reason has answers under it. Remove them first, or move them."));
                    return;
                }
                if (reason.mayEdit && !window.confirm(gettext("Remove this reason? Its history stays, and it can be brought back."))) {
                    return;
                }
                _this.act("remove", reason.id, {version: reason.version}, block);
            });
            meta.appendChild(remove);
        },

        renderProposals: function (block) {
            var _this = this, list = block.proposals, reason = block.data;
            list.textContent = "";
            reason.proposals.forEach(function (proposal) {
                var row = el("div", "reason-proposal");
                var what = proposal.kind === "remove" ? gettext("remove this reason")
                    : (proposal.label ? "[" + proposal.label + "] " : "") +
                      (proposal.text ? "«" + proposal.text + "»" : "") +
                      (proposal.moves ? " " + gettext("(moves it)") : "");
                row.appendChild(el("strong", null, gettext("proposed by") + " " + proposal.author.name + ": "));
                row.appendChild(document.createTextNode(what + " "));
                if (proposal.stale) {
                    row.appendChild(el("em", null, gettext("(made for an older text)") + " "));
                }
                if (proposal.objections) {
                    row.appendChild(el("span", "doc-meta", interpolate(ngettext("%(count)s objection", "%(count)s objections", proposal.objections), {count: proposal.objections}, true) + " "));
                }
                if (proposal.due && !proposal.objections && !proposal.stale) {
                    row.appendChild(el("span", "doc-meta", interpolate(gettext("taken by itself %(when)s, if nobody objects"), {when: new Date(proposal.due).toLocaleString()}, true) + " "));
                }
                function action(label, name, data) {
                    var b = button("link", label);
                    b.addEventListener("click", function () {
                        _this.act(name, proposal.id, data, block);
                    });
                    row.appendChild(b);
                    row.appendChild(document.createTextNode(" "));
                }
                if (proposal.mayDecide) {
                    action(gettext("take it"), "decide", {accept: true});
                    action(gettext("decline"), "decide", {accept: false});
                } else if (proposal.mine) {
                    action(gettext("take it back"), "withdraw", {});
                } else {
                    action(proposal.objected ? gettext("I do not object") : gettext("I object"),
                           "object", {on: !proposal.objected});
                }
                list.appendChild(row);
            });
        },

        renderComments: function (block) {
            var _this = this, box = block.comments, reason = block.data;
            box.hidden = !this.open.comments[reason.id];
            if (box.hidden) {
                return;
            }
            var input = box.querySelector("input"), typed = input ? input.value : "",
                focused = input && document.activeElement === input;
            box.textContent = "";
            var list = el("ul");
            reason.comments.forEach(function (comment) {
                var item = el("li", null, comment.text + " ");
                item.appendChild(el("span", "doc-meta", "— " + comment.author.name));
                if (comment.mine || reason.mayEdit) {
                    var remove = button("link", gettext("remove"));
                    remove.addEventListener("click", function () {
                        _this.act("uncomment", comment.id, {}, block);
                    });
                    item.appendChild(document.createTextNode(" "));
                    item.appendChild(remove);
                }
                list.appendChild(item);
            });
            box.appendChild(list);
            var form = el("form", "reason-comment-form");
            var text = el("input");
            text.maxLength = 1000;
            text.placeholder = gettext("a comment");
            text.setAttribute("aria-label", gettext("a comment"));
            text.value = typed;
            form.appendChild(text);
            var send = button("link", gettext("send"));
            send.type = "submit";
            form.appendChild(send);
            form.addEventListener("submit", function (event) {
                event.preventDefault();
                if (!text.value.trim() || !_this.space.requireName()) {
                    return;
                }
                _this.act("comment", reason.id, {text: text.value, anonymous: _this.anonymous()}, block)
                    .then(function (ok) {
                        if (ok) {
                            var input = block.comments.querySelector("input");
                            if (input) {
                                input.value = "";
                                input.focus();
                            }
                        }
                    });
            });
            box.appendChild(form);
            if (focused) {
                text.focus();
            }
        },

        toggle: function (what, id) {
            this.open[what][id] = !this.open[what][id];
            var block = this.blocks[id];
            if (!block) {
                return;
            }
            if (what === "types") {
                this.renderTypes(block);
            } else if (what === "comments") {
                this.renderMeta(block);
                this.renderComments(block);
                if (this.open.comments[id]) {
                    var input = block.comments.querySelector("input");
                    if (input) {
                        input.focus();
                    }
                }
            } else {
                this.renderMeta(block);
                if (this.open.history[id]) {
                    this.loadHistory(block);
                } else {
                    block.history.hidden = true;
                }
            }
        },

        loadHistory: function (block) {
            var _this = this, reason = block.data;
            fetch(this.url("history", reason.id), {credentials: "same-origin"})
                .then(function (response) {
                    return response.json();
                }).then(function (data) {
                    var box = block.history;
                    box.textContent = "";
                    box.hidden = false;
                    var list = el("ol");
                    (data.history || []).forEach(function (row) {
                        var item = el("li", null, new Date(row.date).toLocaleString() + " :: " +
                                      row.kind + " :: " + (row.author.name || "") + " :: «" + row.text + "» ");
                        if (reason.mayEdit && row.version !== reason.version) {
                            var back = button("link", gettext("bring it back"));
                            back.addEventListener("click", function () {
                                _this.act("restore", reason.id, {revision: row.id}, block);
                            });
                            item.appendChild(back);
                        }
                        list.appendChild(item);
                    });
                    box.appendChild(list);
                }).catch(function () {});
        },

        say: function (block, text) {
            block.message = text;
            this.renderState(block);
            clearTimeout(block.messageTimer);
            var _this = this;
            block.messageTimer = setTimeout(function () {
                block.message = null;
                _this.renderState(block);
            }, 6000);
        },

        // ------------------------------------------------------- actions

        act: function (action, id, data, block) {
            var _this = this;
            if (action !== "signal" && action !== "object" && !this.space.requireName()) {
                return Promise.resolve(false);
            }
            data.anonymous = data.anonymous !== undefined ? data.anonymous : this.anonymous();
            return this.send(this.url(action, id), data).then(function (body) {
                if (body.done === "proposed" && block) {
                    _this.say(block, gettext("Your proposal waits for the author."));
                }
                return _this.done(body, block ? block.id : null).then(function () {
                    return true;
                });
            }).catch(function (error) {
                if (block) {
                    _this.say(block, error.message);
                } else {
                    _this.space.notify(error.message);
                }
                if (error.status === 409) {
                    _this.refresh(true);
                }
                return false;
            });
        },

        change: function (block, data) {
            data.version = block.data.version;
            return this.act("change", block.id, data, block);
        },

        saveText: function (block) {
            var _this = this, text = block.text.value.trim();
            if (!text) {
                this.say(block, gettext("A reason needs words. To take it away, use \"remove\"."));
                block.text.value = block.data.text;
                block.dirty = false;
                return Promise.resolve(false);
            }
            block.dirty = false;
            return this.change(block, {text: text}).then(function (ok) {
                if (!ok) {
                    block.text.value = block.data.text;
                }
                _this.renderState(block);
                return ok;
            });
        },

        reasonKey: function (event, block) {
            var reason = block.data, _this = this;
            if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                if (block.dirty) {
                    block.skipSave = true;
                    this.saveText(block);
                }
                if (!block.slot.hidden) {
                    block.slot.focus();
                }
            } else if (event.key === "Escape") {
                block.text.value = reason.text;
                block.dirty = false;
                block.skipSave = true;
                this.renderState(block);
                block.text.blur();
            } else if (event.key === "Tab") {
                event.preventDefault();
                this.move(block, event.shiftKey ? "out" : "in");
            } else if (event.altKey && (event.key === "ArrowUp" || event.key === "ArrowDown")) {
                event.preventDefault();
                this.move(block, event.key === "ArrowUp" ? "up" : "down");
            } else if (event.key === "ArrowUp" && block.text.selectionStart === 0) {
                var before = this.blockBefore(block.el);
                if (before) {
                    event.preventDefault();
                    before.focus();
                }
            } else if (event.key === "ArrowDown" && block.text.selectionEnd === block.text.value.length) {
                if (!block.slot.hidden) {
                    event.preventDefault();
                    block.slot.focus();
                    block.slot.setSelectionRange(0, 0);
                }
            }
            void _this;
        },

        // the textarea just above a reason: the notes before it
        blockBefore: function (node) {
            var previous = node.previousElementSibling;
            if (previous && previous.classList.contains("reason-block")) {
                var slot = previous.querySelector(".reason-slot");
                return slot && !slot.hidden ? slot : previous.querySelector(".reason-text");
            }
            return this.main;
        },

        siblings: function (reason) {
            return this.reasons.filter(function (r) {
                return r.parent === reason.parent;
            });
        },

        // Tab: under the reason above; Shift-Tab: out, after its parent;
        // Alt+arrows: among its siblings
        move: function (block, where) {
            var reason = block.data, siblings = this.siblings(reason),
                index = siblings.map(function (r) {
                    return r.id;
                }).indexOf(reason.id), data = null;
            if (where === "in") {
                var above = siblings[index - 1];
                if (!above) {
                    return this.say(block, gettext("There is no reason above at the same level to go under."));
                }
                var children = this.reasons.filter(function (r) {
                    return r.parent === above.id;
                });
                data = {parent: above.id};
                if (children.length) {
                    data.after = children[children.length - 1].id;
                }
            } else if (where === "out") {
                if (reason.parent === null) {
                    return this.say(block, gettext("This reason already answers the claim."));
                }
                var parent = this.reasons.filter(function (r) {
                    return r.id === reason.parent;
                })[0];
                data = {parent: parent ? parent.parent : null, after: reason.parent};
            } else if (where === "up") {
                if (index <= 0) {
                    return;
                }
                data = index >= 2 ? {after: siblings[index - 2].id} : {first: true};
            } else if (where === "down") {
                if (index >= siblings.length - 1) {
                    return;
                }
                data = {after: siblings[index + 1].id};
            }
            if (data) {
                if (!("parent" in data)) {
                    data.parent = reason.parent;
                }
                this.change(block, data).then(function () {
                    block.text.focus();
                });
            }
        },

        // --------------------------------------- notes that become reasons

        bindSlot: function (textarea, owner) {
            var _this = this;
            textarea.addEventListener("focus", function () {
                _this.active = textarea;
                if (_this.options.onActive) {
                    _this.options.onActive(textarea);
                }
            });
            textarea.addEventListener("keydown", function (event) {
                if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
                    if (_this.typedLine(textarea, owner)) {
                        event.preventDefault();
                    }
                } else if (event.key === "ArrowUp" && textarea.selectionStart === 0 && owner) {
                    var block = _this.blocks[owner];
                    if (block) {
                        event.preventDefault();
                        block.text.focus();
                    }
                }
            });
        },

        // Enter on "but: ...": the line becomes a reason, and the notes
        // after the line go under it
        typedLine: function (textarea, owner) {
            if (!this.claim || this.creating) {
                return false;
            }
            var value = textarea.value, caret = textarea.selectionEnd,
                start = value.lastIndexOf("\n", caret - 1) + 1,
                end = value.indexOf("\n", caret);
            if (end === -1) {
                end = value.length;
            }
            var parsed = parseTypedLine(value.slice(start, end), this.config.relations);
            if (!parsed) {
                return false;
            }
            if (!this.space.requireName()) {
                return true;
            }
            if (parsed.text.length > (this.config.maxLength || 300)) {
                this.space.notify(gettext("A reason has at most 300 characters. Make it shorter, or keep it as a note."));
                return true;
            }
            var name = owner ? "notes:" + owner : "notes",
                ytext = this.pad.slotText(name);
            if (!ytext) {
                return false;
            }
            // where the line is, in the shared text, also if others type
            var from = Y.createRelativePositionFromTypeIndex(ytext, start),
                to = Y.createRelativePositionFromTypeIndex(ytext, end),
                place = placement(owner, this.reasons),
                data = {premise_type: parsed.relation.type, text: parsed.text,
                        parent: place.parent, anonymous: this.anonymous()},
                _this = this;
            if (place.first) {
                data.first = true;
            }
            if (place.after) {
                data.after = place.after;
            }
            if (parsed.anchor) {
                data.anchor = {text: parsed.anchor};
            }
            this.creating = true;
            this.send(this.config.urls.reasonNew, data).then(function (body) {
                var doc = _this.pad.doc, id = body.reason.id;
                var a = Y.createAbsolutePositionFromRelativePosition(from, doc),
                    b = Y.createAbsolutePositionFromRelativePosition(to, doc);
                if (a && b && a.type === ytext) {
                    var text = ytext.toString(), lineEnd = b.index,
                        rest = text.slice(lineEnd + (text.charAt(lineEnd) === "\n" ? 1 : 0)),
                        cut = a.index;
                    doc.transact(function () {
                        ytext.delete(cut, text.length - cut);
                        if (rest) {
                            doc.getText("notes:" + id).insert(0, rest);
                        }
                    }, assembly.Pad.LOCAL);
                    // the textarea shows the shared text again
                    if (textarea === _this.main) {
                        _this.pad.render();
                    } else if (_this.blocks[owner] && _this.blocks[owner].binding) {
                        _this.blocks[owner].binding.render();
                    }
                }
                return _this.done(body, id).then(function () {
                    var block = _this.blocks[id];
                    if (block && !block.slot.hidden) {
                        block.slot.focus();
                        block.slot.setSelectionRange(0, 0);
                    }
                });
            }).catch(function (error) {
                _this.space.notify(error.message);
            }).then(function () {
                _this.creating = false;
            });
            return true;
        },

        // the end of a quiet round: typed lines become reasons, the rest
        // goes to the end of the notes
        postDraft: function (text) {
            var _this = this, notes = [], typed = [];
            text.split("\n").forEach(function (line) {
                var parsed = _this.claim && parseTypedLine(line, _this.config.relations);
                if (parsed && parsed.text.length <= (_this.config.maxLength || 300)) {
                    typed.push(parsed);
                } else if (line.trim()) {
                    notes.push(line);
                }
            });
            if (notes.length && this.space.sessionId) {
                this.pad.appendLine(this.space.sessionId, notes.join("\n") + "\n");
            }
            var chain = Promise.resolve();
            typed.forEach(function (parsed) {
                chain = chain.then(function () {
                    var data = {premise_type: parsed.relation.type, text: parsed.text,
                                parent: null, anonymous: _this.anonymous()};
                    if (parsed.anchor) {
                        data.anchor = {text: parsed.anchor};
                    }
                    return _this.send(_this.config.urls.reasonNew, data).catch(function (error) {
                        _this.space.notify(error.message);
                    });
                });
            });
            return chain.then(function () {
                if (typed.length) {
                    return _this.done({}, null);
                }
            });
        },

        // a line at the caret of the notes in use (the buttons above)
        insertLine: function (value) {
            var textarea = this.active && document.body.contains(this.active) ? this.active : this.main;
            if (textarea === this.main) {
                this.pad.insertLine(value);
                return;
            }
            var text = textarea.value, at = textarea.selectionEnd,
                lineStart = text.lastIndexOf("\n", at - 1) + 1,
                lineEnd = text.indexOf("\n", at);
            if (lineEnd === -1) {
                lineEnd = text.length;
            }
            if (text.slice(lineStart, lineEnd).trim()) {
                textarea.setRangeText("\n" + value, lineEnd, lineEnd, "end");
            } else {
                textarea.setRangeText(value, at, at, "end");
            }
            textarea.dispatchEvent(new Event("input"));
            textarea.focus();
        },

        // ------------------------------------------------ the notes texts

        // a new session: the texts under the reasons are of its doc
        rebindSlots: function () {
            var _this = this;
            Object.keys(this.blocks).forEach(function (id) {
                var block = _this.blocks[id];
                if (block.binding) {
                    block.binding.destroy();
                }
                block.binding = _this.pad.bindSlot("notes:" + id, block.slot);
                block.slot.hidden = !block.binding;
                if (!block.binding) {
                    block.slot.value = "";
                }
            });
            Object.keys(this.orphans).forEach(function (name) {
                _this.orphans[name].binding.destroy();
                _this.orphans[name].el.remove();
            });
            this.orphans = {};
            this.renderOrphans();
        },

        // the notes under reasons that were removed: they stay, at the end
        renderOrphans: function () {
            var _this = this, known = {};
            if (!this.pad.doc) {
                return;
            }
            this.reasons.forEach(function (reason) {
                known["notes:" + reason.id] = true;
            });
            this.pad.slotNames().forEach(function (name) {
                if (name === "notes" || known[name] || _this.orphans[name]) {
                    return;
                }
                if (!_this.pad.slotText(name).toString()) {
                    return;
                }
                var box = el("div", "reason-orphan");
                box.appendChild(el("p", "doc-meta", gettext("(the reason above these notes was removed)")));
                var area = el("textarea", "reason-slot");
                box.appendChild(area);
                _this.orphansEl.appendChild(box);
                _this.orphans[name] = {el: box, binding: _this.pad.bindSlot(name, area)};
                setTimeout(function () {
                    autosize(area);
                });
            });
            Object.keys(this.orphans).forEach(function (name) {
                if (known[name]) {
                    _this.orphans[name].binding.destroy();
                    _this.orphans[name].el.remove();
                    delete _this.orphans[name];
                }
            });
        },

        // the whole session as plain text, in the order of the editor
        renderText: function () {
            var _this = this, lines = [], pad = this.pad;
            function slot(name, indent) {
                var text = pad.slotText(name);
                text = text ? text.toString() : "";
                if (text.trim()) {
                    text.replace(/\s+$/, "").split("\n").forEach(function (line) {
                        lines.push(indent + line);
                    });
                }
            }
            if (this.claim) {
                lines.push("# " + this.claim.title, "");
            }
            slot("notes", "");
            this.reasons.forEach(function (reason) {
                var indent = new Array(reason.depth + 1).join("  ");
                lines.push(indent + "- " + reason.label + ": " + reason.text);
                slot("notes:" + reason.id, indent + "  ");
            });
            Object.keys(this.orphans).forEach(function (name) {
                slot(name, "");
            });
            void _this;
            return lines.join("\n") + "\n";
        }
    };

    Outline.parseTypedLine = parseTypedLine;
    Outline.placement = placement;
    assembly.Outline = Outline;
})(window.arguman = window.arguman || {});
