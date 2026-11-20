"use strict";

const form = document.querySelector("#comparison-form");
const status = document.querySelector("#comparison-status");
const save = document.querySelector("#etterna-save");
const saveMode = document.querySelector("#save-mode");
const saveStatus = document.querySelector("#save-status");
const results = document.querySelector("#comparison-results");
const mode = document.querySelector("#comparison-mode");
const sort = document.querySelector("#comparison-sort");
const filter = document.querySelector("#games-filter");
const names = {osu: "osu!mania", quaver: "Quaver", etterna: "Etterna"};
const metrics = ["pp", "quaver", "etterna"];
const displayNumber = new Intl.NumberFormat(undefined, {
    minimumFractionDigits: 2, maximumFractionDigits: 2
});
const text = value => value == null ? "—" : displayNumber.format(value);
const saves = new Map();
let modes = {};
let request = null;
let saveRead = 0;

function render() {
    results.hidden = !Object.keys(modes).length && !saves.size;
    const current = modes[mode.value] || {};
    const selected = new Set([...filter.querySelectorAll(":checked")].map(input => input.value));
    const plays = [...(current.plays || []), ...(saves.get(mode.value) || [])]
        .filter(play => selected.has(play.game));
    const rating = play => play.ratings[sort.value] ?? -1;
    plays.sort((a, b) => rating(b) - rating(a));
    const rows = document.createDocumentFragment();
    for (const play of plays) {
        const row = document.createElement("tr");
        for (const value of [names[play.game], [play.title, play.difficulty].filter(Boolean).join(" · "),
            play.mods || "—", play.accuracy == null ? "—" : text(play.accuracy) + "%",
            ...metrics.map(metric => text(play.ratings[metric]))]) {
            row.insertCell().textContent = value;
        }
        rows.append(row);
    }
    document.querySelector("#comparison-plays").replaceChildren(rows);
    document.querySelector("#comparison-empty").hidden = plays.length > 0;

    const cards = document.createDocumentFragment();
    for (const [game, name] of Object.entries(names)) {
        const official = current.official?.[game];
        const projected = current.projected?.[game];
        if (official == null && projected == null) continue;
        const card = document.createElement("article");
        card.className = "game " + game;
        const heading = document.createElement("h2");
        heading.textContent = name;
        const ratingLine = document.createElement("p");
        ratingLine.textContent = `Official rating ${text(official?.[0])}` +
            (official?.[1] == null ? "" : ` · Rank #${official[1].toLocaleString()}`);
        card.append(heading, ratingLine);
        if (projected != null) {
            const comparisonLine = document.createElement("p");
            comparisonLine.textContent = `Projected rating ${text(projected)}`;
            card.append(comparisonLine);
        }
        cards.append(card);
    }
    document.querySelector("#comparison-stats").replaceChildren(cards);
}

form.addEventListener("submit", async event => {
    event.preventDefault();
    if (request) return;
    const active = new AbortController();
    request = active;
    status.textContent = "Loading public scores and calculating ratings…";
    try {
        const response = await fetch("/compare", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(Object.fromEntries(new FormData(form))),
            signal: active.signal
        });
        const data = await response.json();
        if (request !== active) return;
        if (!response.ok) throw new Error(data.error || "Comparison unavailable.");
        modes = data.modes;
        status.textContent = Object.values(data.errors).join(" ");
        render();
    } catch (error) {
        if (request === active) status.textContent = error.message;
    } finally {
        if (request === active) request = null;
    }
});

function clearComparison() {
    request?.abort();
    request = null;
    saveRead++;
    modes = {};
    saves.clear();
    save.value = "";
    status.textContent = "";
    saveStatus.textContent = "";
    render();
}

form.addEventListener("reset", clearComparison);
window.addEventListener("pagehide", () => {
    form.reset();
});
for (const control of [mode, sort, filter]) control.addEventListener("change", render);

async function readSave(file) {
    const limit = 64 * 1024 * 1024;
    if (file.size > limit) throw new Error("The Etterna save exceeds 64 MB.");
    let stream = file.stream();
    if (/\.gz$/i.test(file.name)) stream = stream.pipeThrough(new DecompressionStream("gzip"));
    const reader = stream.getReader();
    const decoder = new TextDecoder();
    let source = "";
    let size = 0;
    try {
        for (;;) {
            const {done, value} = await reader.read();
            if (done) break;
            size += value.byteLength;
            if (size > limit) throw new Error("The unpacked Etterna save exceeds 64 MB.");
            source += decoder.decode(value, {stream: true});
        }
        source += decoder.decode();
    } finally {
        await reader.cancel();
    }
    if (/<!\s*(?:DOCTYPE|ENTITY)\b/i.test(source)) {
        throw new Error("Etterna saves cannot contain XML entity declarations.");
    }
    const document = new DOMParser().parseFromString(source, "application/xml");
    if (document.documentElement?.localName !== "Stats" || !document.querySelector("Stats > PlayerScores")) {
        throw new Error("Choose a valid Etterna.xml or Etterna.xml.gz save.");
    }
    const isTrue = value => /^(1|true)$/i.test(value?.trim() || "");
    const field = (element, selector) => element.querySelector(selector)?.textContent;
    const plays = [];
    for (const chart of document.querySelectorAll("Stats > PlayerScores > Chart")) {
        if (!/^X[0-9a-f]{40}$/i.test(chart.getAttribute("Key") || "")) continue;
        for (const group of chart.querySelectorAll(":scope > ScoresAt")) {
            const rate = Number(group.getAttribute("Rate"));
            if (!(rate > 0 && rate <= 100)) continue;
            let best = null;
            let eligibleBest = null;
            for (const score of group.querySelectorAll(":scope > Score")) {
                const ssr = Number(field(score, "SkillsetSSRs > Overall"));
                if (!score.getAttribute("Key") || !(ssr > 0 && ssr <= 100) ||
                    !isTrue(field(score, "EtternaValid")) || field(score, "Grade") === "Failed") continue;
                const wife = field(score, "WifeScore");
                const accuracy = wife?.trim() ? Number(wife) : NaN;
                const play = {
                    game: "etterna", title: chart.getAttribute("Song") || "Unknown chart",
                    difficulty: chart.getAttribute("Steps"), mods: text(rate) + "×",
                    accuracy: wife != null && accuracy >= 0 && accuracy <= 1 ? accuracy * 100 : null,
                    ratings: {etterna: ssr}
                };
                if (!best || ssr > best.ratings.etterna) best = play;
                const eligible = field(score, "SSRCalcVersion") === "527" &&
                    isTrue(field(score, "NoChordCohesion")) &&
                    ["Stream", "Jumpstream", "Handstream", "Stamina", "JackSpeed", "Chordjack", "Technical"]
                        .every(skill => {
                            const value = field(score, "SkillsetSSRs > " + skill);
                            return Boolean(value?.trim()) && Number(value) >= 0 && Number(value) <= 100;
                        });
                if (eligible && (!eligibleBest || ssr > eligibleBest.ratings.etterna)) eligibleBest = play;
            }
            if (best) plays.push(eligibleBest || best);
        }
    }
    return plays;
}

save.addEventListener("change", async () => {
    const file = save.files[0];
    if (!file) return;
    const currentRead = ++saveRead;
    const keys = saveMode.value;
    saveStatus.textContent = "Reading your Etterna save in this browser…";
    try {
        const plays = await readSave(file);
        if (currentRead !== saveRead) return;
        saves.set(keys, plays);
        mode.value = keys;
        saveStatus.textContent = `${plays.length} Etterna plays loaded for ${keys}K.`;
        render();
    } catch (error) {
        if (currentRead === saveRead) saveStatus.textContent = error.message;
    } finally {
        if (currentRead === saveRead) save.value = "";
    }
});
