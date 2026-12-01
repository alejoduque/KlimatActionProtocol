// A date from the notes or the board: plan a meeting of the space, and put
// it in a calendar. "Google Calendar" opens the calendar of this browser,
// with the meeting filled in; the person saves it there with their own
// Google account (KLAP never sees it). ".ics" works with every calendar.
//
//   var dates = new arguman.assembly.DateForm({
//       dialog: element,                       // <dialog id="date-dialog">
//       plan: function (fields) {},            // -> Promise of the meeting
//       canPlan: function () {},               // false: say why, and stop
//       planned: function (meeting, line) {}   // after it is planned
//   });
//   dates.open("title from the selection");

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    function pad2(n) {
        return (n < 10 ? "0" : "") + n;
    }

    // "2026-12-03 18:00", in the time of this browser
    function localStamp(date) {
        return date.getFullYear() + "-" + pad2(date.getMonth() + 1) + "-" + pad2(date.getDate()) +
               " " + pad2(date.getHours()) + ":" + pad2(date.getMinutes());
    }

    // the line for the notes
    function meetingLine(start, title) {
        return gettext("meeting") + ": " + localStamp(start) + (title ? " " + title : "");
    }

    function DateForm(options) {
        this.options = options;
        this.dialog = options.dialog;
        this.form = this.dialog.querySelector("form");
        this.result = this.dialog.querySelector(".date-result");
        this.bind();
    }

    DateForm.prototype = {
        field: function (name) {
            return this.form.elements[name];
        },

        bind: function () {
            var _this = this;
            this.form.addEventListener("submit", function (event) {
                event.preventDefault();
                var google = event.submitter ? event.submitter.value === "google"
                    : true;
                _this.submit(google);
            });
            this.dialog.querySelector(".date-close").addEventListener("click", function () {
                _this.close();
            });
            this.dialog.addEventListener("cancel", function () {
                _this.close();
            });
        },

        open: function (title) {
            if (this.options.canPlan && !this.options.canPlan()) {
                return;
            }
            var tomorrow = new Date();
            tomorrow.setDate(tomorrow.getDate() + 1);
            this.field("title").value = (title || "").replace(/\s+/g, " ").trim().slice(0, 200);
            if (!this.field("day").value) {
                this.field("day").value = tomorrow.getFullYear() + "-" + pad2(tomorrow.getMonth() + 1) +
                                          "-" + pad2(tomorrow.getDate());
                this.field("time").value = "18:00";
            }
            this.form.hidden = false;
            this.result.hidden = true;
            this.result.textContent = "";
            if (this.dialog.showModal) {
                this.dialog.showModal();
            } else {
                this.dialog.setAttribute("open", "");
            }
            (this.field("title").value ? this.field("day") : this.field("title")).focus();
        },

        close: function () {
            if (this.dialog.close) {
                this.dialog.close();
            } else {
                this.dialog.removeAttribute("open");
            }
        },

        start: function () {
            var day = this.field("day").value, time = this.field("time").value || "00:00",
                parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day), clock = /^(\d{2}):(\d{2})/.exec(time);
            if (!parts || !clock) {
                return null;
            }
            var start = new Date(Number(parts[1]), Number(parts[2]) - 1, Number(parts[3]),
                                 Number(clock[1]), Number(clock[2]));
            return isNaN(start.getTime()) ? null : start;
        },

        submit: function (google) {
            var _this = this, start = this.start(), title = this.field("title").value.trim(),
                say = this.options.notify;
            if (!title) {
                say(gettext("The meeting needs a title."));
                this.field("title").focus();
                return;
            }
            if (!start) {
                say(gettext("The date or the time is not valid."));
                return;
            }
            // ("minutes": a form already has a "length")
            var end = new Date(start.getTime() + (Number(this.field("minutes").value) || 90) * 60000);
            // a window opened now, in the click: browsers block windows
            // that open later, after the answer of the server
            var win = google ? window.open("about:blank", "_blank") : null;
            this.options.plan({
                title: title,
                starts_at: start.toISOString(),
                ends_at: end.toISOString(),
                note: ""
            }).then(function (meeting) {
                if (win) {
                    try {
                        win.opener = null;
                        win.location.href = meeting.google;
                    } catch (e) {
                        win = null;
                    }
                }
                _this.showResult(meeting, google, !!win);
                _this.options.planned(meeting, meetingLine(start, title));
            }).catch(function (error) {
                if (win) {
                    win.close();
                }
                say(error && error.message ? error.message : gettext("The connection failed."));
            });
        },

        showResult: function (meeting, google, opened) {
            var result = this.result;
            result.textContent = "";
            var text = document.createElement("p");
            text.textContent = google && opened
                ? gettext("Planned. Google Calendar is open in a new tab: save the meeting there.")
                : gettext("Planned. Put it in your calendar:");
            result.appendChild(text);
            var links = document.createElement("p");
            [[meeting.google, gettext("Google Calendar")], [meeting.ics, gettext("file for other calendars (.ics)")]]
                .forEach(function (pair, index) {
                    var link = document.createElement("a");
                    link.href = pair[0];
                    link.textContent = pair[1];
                    if (index === 0) {
                        link.target = "_blank";
                        link.rel = "noopener noreferrer";
                    } else {
                        link.setAttribute("download", "");
                    }
                    if (index) {
                        links.appendChild(document.createTextNode(" :: "));
                    }
                    links.appendChild(link);
                });
            result.appendChild(links);
            this.form.hidden = true;
            result.hidden = false;
        }
    };

    DateForm.localStamp = localStamp;
    DateForm.meetingLine = meetingLine;
    assembly.DateForm = DateForm;
})(window.arguman = window.arguman || {});
