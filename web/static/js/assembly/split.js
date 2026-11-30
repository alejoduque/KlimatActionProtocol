// A handle that changes the size of a part of the page, and folds it away.
// Drag it (mouse, pen or finger), use the arrow keys on it, or double-click
// it to fold. The size and the fold are kept in this browser only
// (localStorage, when the browser allows it); without them the page uses
// its defaults.
//
//   new arguman.assembly.Split(handle, {
//       name: "chat",            // the key in localStorage
//       axis: "y",               // "y": the handle moves up and down
//       grow: -1,                // -1: moving up/left makes the part bigger
//       min: 80, max: function () { return 600; },
//       initial: function () { return 240; },
//       folded: false,           // when nothing is kept
//       apply: function (size, folded) { ... }   // set the size on the page
//   });

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var STEP = 24;

    function load(name) {
        try {
            return JSON.parse(localStorage.getItem("klap.space.split." + name)) || null;
        } catch (e) {
            return null;
        }
    }

    function save(name, value) {
        try {
            localStorage.setItem("klap.space.split." + name, JSON.stringify(value));
        } catch (e) {}
    }

    function Split(handle, options) {
        var kept = load(options.name) || {};
        this.handle = handle;
        this.options = options;
        this.size = typeof kept.size === "number" ? kept.size : null;
        this.folded = typeof kept.folded === "boolean" ? kept.folded : !!options.folded;
        this.bind();
        this.apply();
    }

    Split.prototype = {
        bind: function () {
            var _this = this, handle = this.handle, options = this.options,
                start = null;

            handle.addEventListener("pointerdown", function (event) {
                // the buttons on the handle stay buttons
                if (event.button !== 0 || event.target.closest("button, a, input")) {
                    return;
                }
                event.preventDefault();
                start = {
                    at: options.axis === "y" ? event.clientY : event.clientX,
                    size: _this.folded ? options.min : _this.current(),
                    moved: false
                };
                handle.setPointerCapture(event.pointerId);
                handle.classList.add("is-dragging");
            });
            handle.addEventListener("pointermove", function (event) {
                if (!start) {
                    return;
                }
                var at = options.axis === "y" ? event.clientY : event.clientX,
                    delta = (at - start.at) * (options.grow || 1);
                if (!start.moved && Math.abs(delta) < 4) {
                    return;  // a click, not a drag
                }
                start.moved = true;
                _this.folded = false;
                _this.size = _this.clamp(start.size + delta);
                _this.apply();
            });
            function end(event) {
                if (!start) {
                    return;
                }
                handle.classList.remove("is-dragging");
                try {
                    handle.releasePointerCapture(event.pointerId);
                } catch (e) {}
                if (start.moved) {
                    _this.keep();
                }
                start = null;
            }
            handle.addEventListener("pointerup", end);
            handle.addEventListener("pointercancel", end);

            handle.addEventListener("dblclick", function (event) {
                if (!event.target.closest("button, a, input")) {
                    _this.toggle();
                }
            });
            handle.addEventListener("keydown", function (event) {
                if (event.target !== handle) {
                    return;
                }
                var key = event.key, bigger = options.grow === -1
                    ? (options.axis === "y" ? "ArrowUp" : "ArrowLeft")
                    : (options.axis === "y" ? "ArrowDown" : "ArrowRight"),
                    smaller = {ArrowUp: "ArrowDown", ArrowDown: "ArrowUp",
                               ArrowLeft: "ArrowRight", ArrowRight: "ArrowLeft"}[bigger];
                if (key === "Enter" || key === " ") {
                    event.preventDefault();
                    _this.toggle();
                } else if (key === bigger || key === smaller) {
                    event.preventDefault();
                    _this.folded = false;
                    _this.size = _this.clamp(_this.current() + (key === bigger ? STEP : -STEP));
                    _this.apply();
                    _this.keep();
                }
            });
        },

        current: function () {
            return this.size !== null ? this.clamp(this.size) : this.clamp(this.options.initial());
        },

        clamp: function (size) {
            var max = this.options.max ? this.options.max() : Infinity;
            return Math.round(Math.max(this.options.min || 0, Math.min(max, size)));
        },

        apply: function () {
            var size = this.current();
            this.handle.setAttribute("aria-valuenow", this.folded ? 0 : size);
            this.handle.setAttribute("aria-expanded", !this.folded);
            this.options.apply(size, this.folded);
        },

        keep: function () {
            save(this.options.name, {size: this.size, folded: this.folded});
        },

        toggle: function () {
            this.setFolded(!this.folded);
        },

        setFolded: function (folded) {
            this.folded = folded;
            this.apply();
            this.keep();
        },

        // the window changed: the size stays within the new limits
        refit: function () {
            this.apply();
        }
    };

    assembly.Split = Split;
})(window.arguman = window.arguman || {});
