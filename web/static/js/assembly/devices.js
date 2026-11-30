// Devices for the people strip (presence.js): which browser and system this
// is (to say where a blocked camera or microphone is allowed again), one
// shared AudioContext, and a sound meter in text: "mic [#####.....]".
// No colour, no images: the meter is a line of Courier like the rest.

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    // ------------------------------------------------------------ platform

    function detect() {
        var ua = navigator.userAgent || "",
            touchMac = /Macintosh/.test(ua) && navigator.maxTouchPoints > 1,
            platform = {
                android: /Android/i.test(ua),
                ios: /iPhone|iPad|iPod/i.test(ua) || touchMac,
                mac: /Macintosh/.test(ua) && !touchMac,
                windows: /Windows/.test(ua),
                // apps that open links in their own window, without camera
                inApp: /FBAN|FBAV|FB_IAB|Instagram|Line\/|WhatsApp|Snapchat|TikTok|musical_ly|LinkedInApp|Twitter|GSA\//i.test(ua) ||
                    (/Android/i.test(ua) && /; wv\)/.test(ua))
            },
            browser = "";
        if (navigator.brave) {
            browser = "Brave";
        } else if (/SamsungBrowser/.test(ua)) {
            browser = "Samsung Internet";
        } else if (/Firefox|FxiOS/.test(ua)) {
            browser = "Firefox";
        } else if (/EdgA?\/|EdgiOS/.test(ua)) {
            browser = "Edge";
        } else if (/OPR\/|Opera/.test(ua)) {
            browser = "Opera";
        } else if (/CriOS|Chrome/.test(ua)) {
            browser = "Chrome";
        } else if (/Safari/.test(ua)) {
            browser = "Safari";
        }
        platform.browser = browser;
        return platform;
    }

    var platform = assembly.platform = detect();

    // Where the system lets a browser use the camera and the microphone, for
    // this system. Shown when the refusal does not come from the site
    // setting of the browser, or when the browser never asks.
    function systemHelp() {
        var name = {browser: platform.browser || gettext("this browser")};
        if (platform.android) {
            return interpolate(gettext("Android does not let %(browser)s use the camera and the microphone. Open the Settings of the phone :: Apps :: %(browser)s :: Permissions. Allow Camera and Microphone. Then come back and press \"allow camera and microphone\"."), name, true);
        }
        if (platform.ios) {
            return interpolate(gettext("iOS does not let %(browser)s use the camera and the microphone. Open Settings :: %(browser)s. Allow Camera and Microphone. Then reload this page."), name, true);
        }
        if (platform.mac) {
            return interpolate(gettext("macOS does not let %(browser)s use the camera and the microphone. Open System Settings :: Privacy & Security :: Camera, and Microphone. Turn on %(browser)s. Then start the browser again."), name, true);
        }
        if (platform.windows) {
            return interpolate(gettext("Windows does not let %(browser)s use the camera and the microphone. Open Settings :: Privacy :: Camera, and Microphone. Allow apps (also desktop apps) to use them. Then try again."), name, true);
        }
        return gettext("The system does not let this browser use the camera and the microphone. Open the privacy settings of your computer or phone, allow them for this browser, and try again.");
    }

    // where the site setting of the browser is
    function siteHelp() {
        if (platform.android || platform.ios) {
            return interpolate(gettext("In %(browser)s: touch the icon at the left of the address :: Permissions (or Site settings). Allow Camera and Microphone. Then reload the page."),
                               {browser: platform.browser || gettext("the browser")}, true);
        }
        return gettext("Click the icon at the left of the address. Allow the camera and the microphone. Then reload the page.");
    }

    function inAppHelp() {
        return gettext("This app opens links in its own window, and that window cannot use the camera or the microphone. Open this page in your browser (Chrome, Safari, Firefox or Brave): use the menu of the app, \"open in browser\", or copy the link.");
    }

    // Brave can block every call when its WebRTC setting is strict
    function networkHelp() {
        if (platform.browser === "Brave") {
            return gettext("If nobody hears or sees you: in Brave, open Settings :: Privacy and security :: WebRTC IP handling policy. Do not use \"Disable non-proxied UDP\".");
        }
        return "";
    }

    assembly.deviceHelp = {
        system: systemHelp,
        site: siteHelp,
        inApp: inAppHelp,
        network: networkHelp
    };

    // ---------------------------------------------------------- audio level

    var context = null;

    // one AudioContext for all meters. Browsers start it suspended until
    // the person touches the page; resume() is called on every touch.
    assembly.audioContext = function () {
        var Context = window.AudioContext || window.webkitAudioContext;
        if (!context && Context) {
            try {
                context = new Context();
            } catch (e) {
                context = null;
            }
        }
        return context;
    };

    assembly.resumeAudio = function () {
        if (context && context.state === "suspended") {
            context.resume().catch(function () {});
        }
    };

    var CELLS = 10, FLOOR_DB = -60;

    // A sound meter for the audio of a stream, written in element as text.
    // options.label: the text before the bar; options.onSilence(seconds):
    // called while the level stays at the floor; options.onSound().
    function Meter(stream, element, options) {
        this.element = element;
        this.options = options || {};
        this.level = 0;
        this.quietSince = Date.now();
        var ctx = assembly.audioContext(),
            tracks = stream && stream.getAudioTracks ? stream.getAudioTracks() : [];
        if (!ctx || !tracks.length) {
            this.render(0);
            return;
        }
        try {
            // a stream of its own: a source keeps its stream, and the
            // stream of a tile changes when people turn devices on and off
            this.source = ctx.createMediaStreamSource(new MediaStream(tracks));
            this.analyser = ctx.createAnalyser();
            this.analyser.fftSize = 512;
            this.analyser.smoothingTimeConstant = 0.3;
            this.source.connect(this.analyser);
            this.data = new Uint8Array(this.analyser.fftSize);
        } catch (e) {
            this.analyser = null;
        }
        this.timer = setInterval(this.tick.bind(this), 100);
        this.render(0);
    }

    Meter.prototype = {
        tick: function () {
            if (!this.analyser) {
                return;
            }
            this.analyser.getByteTimeDomainData(this.data);
            var sum = 0;
            for (var i = 0; i < this.data.length; i++) {
                var sample = (this.data[i] - 128) / 128;
                sum += sample * sample;
            }
            var rms = Math.sqrt(sum / this.data.length),
                db = rms > 0 ? 20 * Math.log(rms) / Math.LN10 : FLOOR_DB,
                level = Math.max(0, Math.min(1, (db - FLOOR_DB) / -FLOOR_DB));
            // falls slowly, so short sounds stay readable
            this.level = Math.max(level, this.level * 0.8);
            this.render(this.level);

            var now = Date.now(), options = this.options;
            if (level > 0.25) {
                if (this.silent && options.onSound) {
                    options.onSound();
                }
                this.silent = false;
                this.quietSince = now;
            } else if (options.onSilence && context && context.state === "running") {
                var seconds = (now - this.quietSince) / 1000;
                if (seconds > (options.silenceAfter || 8) && !this.silent) {
                    this.silent = true;
                    options.onSilence(seconds);
                }
            }
        },

        render: function (level) {
            var cells = Math.round(level * CELLS), bar = "";
            for (var i = 0; i < CELLS; i++) {
                bar += i < cells ? "#" : ".";
            }
            this.element.textContent = (this.options.label || "") + "[" + bar + "]";
            this.element.setAttribute("data-level", cells);
        },

        stop: function () {
            clearInterval(this.timer);
            try {
                this.source && this.source.disconnect();
            } catch (e) {}
            this.analyser = null;
            this.element.textContent = "";
        }
    };

    assembly.Meter = Meter;
})(window.arguman = window.arguman || {});
