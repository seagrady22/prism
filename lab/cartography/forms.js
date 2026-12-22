// Batch input is a whitespace-delimited list of finite, bounded cases.
"use strict";
const fs = require("node:fs");

function fib(n) {
    const terms = [0, 1];
    for (let i = 2; i <= +n; i++) terms.push(terms[i-1] + terms[i-2]);
    return terms[+n];
}

function carbonCount(text) {
    const symbols = text.match(/C(?![a-z])\d*/g) || [];
    return symbols.reduce((total, x) => total + Number(x.slice(1) || 1), 0);
}

function joules(massKg) {
    const c = 299792458;
    return c * Number(massKg) * c;
}

function midiNumber(frequency) {
    return 12 * (Math.log2(frequency) - Math.log2(440)) + 69;
}

function closestApproach(axisAU, e) {
    return Number(axisAU) - axisAU * e;
}

function countPatterns(duration) {
    let a = 1, b = 1;
    for (let n = 0; n < Number(duration); ++n) [a, b] = [b, a + b];
    return a;
}

function extendPatterns(beats, allowed) {
    const ways = new Array(Number(beats) + 1).fill(0);
    ways[0] = 1;
    for (let i = 0; i < ways.length; ++i) {
        for (const d of allowed) {
            if (i + Number(d) < ways.length) ways[i + Number(d)] += ways[i];
        }
    }
    return ways[ways.length - 1];
}

const entries = {fib, carbonCount, joules, midiNumber, closestApproach, countPatterns, extendPatterns};
for (const row of fs.readFileSync(0, "utf8").trim().split(/\r?\n/)) {
    const [name, ...args] = row.trim().split(/\s+/);
    console.log(entries[name](...args));
}
