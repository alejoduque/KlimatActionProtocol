// A pastel colour for each person in a space: a hairline on their tile,
// their caret in the notes (carets.js) and their hand on the board.
// Colour marks people only; everything else stays black on white.
//
// The colour comes from the account of the browser (the same in every
// tab and after a reload). When two people present would get the same
// colour, the one later in the order takes the next free one. Every
// browser sorts the same people the same way, so all see the same colours.

(function (arguman) {
    "use strict";

    var assembly = arguman.assembly = arguman.assembly || {};

    var PALETTE = [
        "#f4b6c2",  // rose
        "#a9d3f5",  // sky
        "#bfe3a8",  // leaf
        "#f9dc8f",  // butter
        "#d4bdf0",  // lilac
        "#9fe0da",  // mint
        "#f6c39a",  // apricot
        "#dfeb9a",  // lime
        "#bcc8f4",  // periwinkle
        "#f2b3e0",  // orchid
        "#b3dfc4",  // sage
        "#ecc9a8"   // sand
    ];

    function hash(text) {
        var value = 2166136261;
        for (var i = 0; i < text.length; i++) {
            value ^= text.charCodeAt(i);
            value = Math.imul(value, 16777619) >>> 0;
        }
        return value;
    }

    // people: {id: key}; returns {id: colour}. The same key (one person in
    // two tabs) keeps one colour.
    function assign(people) {
        var ids = Object.keys(people).sort(function (a, b) {
                var ka = String(people[a]), kb = String(people[b]);
                return ka < kb ? -1 : ka > kb ? 1 : (a < b ? -1 : a > b ? 1 : 0);
            }),
            byKey = {}, taken = {}, result = {};
        ids.forEach(function (id) {
            var key = String(people[id]);
            if (byKey[key] === undefined) {
                var index = hash(key) % PALETTE.length, tries = 0;
                while (taken[index] && tries < PALETTE.length) {
                    index = (index + 1) % PALETTE.length;
                    tries++;
                }
                taken[index] = true;
                byKey[key] = index;
            }
            result[id] = PALETTE[byKey[key]];
        });
        return result;
    }

    assembly.colours = {PALETTE: PALETTE, assign: assign};
})(window.arguman = window.arguman || {});
