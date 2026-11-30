"use strict";

const form = document.querySelector("#comparison-form");
const status = document.querySelector("#comparison-status");
const save = document.querySelector("#etterna-save");
const saveMode = document.querySelector("#save-mode");
const saveStatus = document.querySelector("#save-status");
const ppControls = document.querySelector("#etterna-pp-controls");
const ppCharts = document.querySelector("#etterna-pp-charts");
const ppButton = document.querySelector("#etterna-pp-button");
const ppStatus = document.querySelector("#etterna-pp-status");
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
let ppRequest = null;
let etternaRatingModel;

function chartName(play) {
    return [play.title, play.difficulty].filter(Boolean).join(" · ");
}

function accuracyText(play) {
    return play.accuracy == null ? "—" : text(play.accuracy) + "%";
}

function renderRows(target, plays, cells) {
    const rows = document.createDocumentFragment();
    for (const play of plays) {
        const row = document.createElement("tr");
        for (const value of cells(play)) {
            row.insertCell().textContent = value;
        }
        rows.append(row);
    }
    document.querySelector(target).replaceChildren(rows);
}

async function loadEtternaRatingModel() {
    if (!etternaRatingModel) {
        const response = await fetch("/etterna-rating-model.json");
        if (!response.ok) throw new Error("SSR estimates are temporarily unavailable.");
        etternaRatingModel = await response.json();
    }
    return etternaRatingModel;
}

function estimateFromSSR(play, model) {
    play.ssrEstimates = {};
    const ssr = play.ratings.etterna;
    for (const metric of ["pp", "quaver"]) {
        const {fit, ssr: [min, max], residual} = model[metric];
        const center = fit[0] + fit[1] * Math.log1p(ssr);
        const valueAt = offset => Math.max(0, Math.expm1(center + offset));
        play.ssrEstimates[metric] = {
            range: residual.map(valueAt), extrapolated: ssr < min || ssr > max
        };
        play.ratings[metric] = valueAt(0);
    }
}

function ratingText(play, metric) {
    if (metric === "pp" && play.ppRange) {
        const [low, high] = play.ppRange.map(text);
        return low === high ? `≈ ${low}` : `≈ ${low}–${high}`;
    }
    const estimate = play.ssrEstimates?.[metric];
    if (estimate) {
        const scale = metric === "pp" ? 1 : 10;
        const low = Math.floor(estimate.range[0] * scale) / scale;
        const high = Math.ceil(estimate.range[1] * scale) / scale;
        return `${low}–${high}${estimate.extrapolated ? "*" : "†"}`;
    }
    return text(play.ratings[metric]);
}

function render() {
    results.hidden = !Object.keys(modes).length && !saves.size;
    ppControls.hidden = !(saves.get(saveMode.value) || []).length;
    ppButton.disabled = ppRequest != null;
    const current = modes[mode.value] || {};
    const selected = new Set([...filter.querySelectorAll(":checked")].map(input => input.value));
    const candidates = (current.plays || []).filter(play => selected.has(play.game));
    const complete = candidates.filter(play => metrics.every(metric => Number.isFinite(play.ratings[metric])));
    const imported = selected.has("etterna") ? (saves.get(mode.value) || []) : [];
    const plays = [...complete, ...imported];
    document.querySelector("#etterna-estimate-note").hidden =
        !imported.some(play => play.ssrEstimates);
    plays.sort((a, b) => (b.ratings[sort.value] ?? -1) - (a.ratings[sort.value] ?? -1));
    renderRows("#comparison-plays", plays, play =>
        [play.game === "osu" ? "o!mania" : names[play.game], chartName(play), play.mods || "—", accuracyText(play),
            ...metrics.map(metric => ratingText(play, metric))]);
    document.querySelector("#comparison-coverage").textContent = [
        candidates.length ? `Showing ${complete.length} of ${candidates.length} public scores with all three ratings.` : "",
        imported.length ? `Showing ${imported.length} scores from your Etterna save.` : ""
    ].filter(Boolean).join(" ") || "No scores for this selection.";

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
            const rank = current.projected_ranks?.[game] ?? "calculating…";
            comparisonLine.textContent = `Projected rating ${text(projected)} · Rank ${rank}`;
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
    status.textContent = "Loading public scores…";
    try {
        const response = await fetch("/compare", {
            method: "POST",
            headers: {"Content-Type": "application/json", "Accept": "application/x-ndjson"},
            body: JSON.stringify(Object.fromEntries(new FormData(form))),
            signal: active.signal
        });
        if (!response.ok) {
            const data = await response.json();
            throw new Error(data.error || "Comparison unavailable.");
        }
        const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
        let pending = "";
        try {
            for (;;) {
                const {done, value} = await reader.read();
                if (request !== active) return;
                if (done) throw new Error("The comparison stopped before all ratings were calculated.");
                pending += value;
                const lines = pending.split("\n");
                pending = lines.pop();
                for (const line of lines) {
                    const data = JSON.parse(line);
                    if (data.error) throw new Error(data.error);
                    modes = data.modes;
                    status.textContent = [
                        ...Object.values(data.errors),
                        ...(data.done ? [] : [data.ranking ? "Looking up projected ranks…"
                            : "Calculating cross-game ratings… Scores appear when all three ratings are ready."])
                    ].join(" ");
                    render();
                    if (data.done) return;
                }
            }
        } finally {
            await reader.cancel();
        }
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
    ppRequest?.abort();
    ppCharts.value = "";
    ppStatus.textContent = "";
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
saveMode.addEventListener("change", () => {
    ppStatus.textContent = "";
    render();
});

function scoreEvidence(score) {
    const read = selector => score.querySelector(selector)?.textContent.trim();
    const count = selector => {
        const value = read(selector);
        return /^\d{1,7}$/.test(value || "") ? Number(value) : null;
    };
    const number = selector => {
        const value = read(selector);
        return value ? Number(value) : NaN;
    };
    if (read("wv") != null && read("wv") !== "3") return null;
    const holds = score.querySelector("HoldNoteScores")
        ? ["Held", "LetGo", "MissedHold"].map(kind => count(`HoldNoteScores > ${kind}`))
        : [0, 0, 0];
    if (holds.includes(null)) return null;
    const mines = count("TapNoteScores > HitMine") || 0;
    for (const [bucket, wife, scale] of [
        ["TNSNormalized", number("SSRNormPercent"), 1],
        ["TapNoteScores", number("WifeScore"), number("JudgeScale")]
    ]) {
        const taps = ["W1", "W2", "W3", "W4", "W5", "Miss"].map(kind => count(`${bucket} > ${kind}`));
        if (wife >= 0 && wife <= 1 && scale >= 0.2 && scale <= 2 &&
            !taps.includes(null) && taps.some(Boolean)) return {taps, holds, wife, scale, mines};
    }
    return null;
}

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
                    game: "etterna", local: true, title: chart.getAttribute("Song") || "Unknown chart",
                    difficulty: chart.getAttribute("Steps"), mods: text(rate) + "×",
                    accuracy: wife != null && accuracy >= 0 && accuracy <= 1 ? accuracy * 100 : null,
                    chart: chart.getAttribute("Key"), rate, evidence: scoreEvidence(score),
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
    ppRequest?.abort();
    ppStatus.textContent = "";
    const keys = saveMode.value;
    saveStatus.textContent = "Reading your Etterna save in this browser…";
    try {
        const [plays, model] = await Promise.all([
            readSave(file), loadEtternaRatingModel().catch(() => null)
        ]);
        if (currentRead !== saveRead) return;
        if (model) {
            for (const play of plays) estimateFromSSR(play, model);
        }
        saves.set(keys, plays);
        mode.value = keys;
        filter.querySelector('[value="etterna"]').checked = true;
        if (!Object.keys(modes).length) sort.value = "etterna";
        saveStatus.textContent = `${plays.length} Etterna plays loaded for ${keys}K.` +
            (model ? "" : " SSR estimates are temporarily unavailable.");
        render();
        if (plays.length) results.scrollIntoView({block: "start"});
    } catch (error) {
        if (currentRead === saveRead) saveStatus.textContent = error.message;
    } finally {
        if (currentRead === saveRead) save.value = "";
    }
});

ppButton.addEventListener("click", async () => {
    const keys = saveMode.value;
    const plays = saves.get(keys);
    if (!plays?.length || ppRequest) return;
    const active = new AbortController();
    ppRequest = active;
    ppStatus.textContent = "Estimating PP from chart and judgement data…";
    render();
    try {
        const files = [...ppCharts.files];
        const uploadLimit = 16 * 1024 * 1024;
        if (files.length > 32 || files.some(file => file.size > uploadLimit / 2)) {
            throw new Error("Choose up to 32 chart files, each under 8 MB.");
        }
        if (files.reduce((total, file) => total + file.size, 0) > uploadLimit) {
            throw new Error("Choose a smaller set of chart files.");
        }
        const charts = await Promise.all(files.map(file => file.text()));
        let rated = 0;
        for (let offset = 0; offset < plays.length; offset += 500) {
            const batch = plays.slice(offset, offset + 500);
            const scores = batch.map(({chart, rate, evidence}) => ({chart, rate, evidence}));
            const body = JSON.stringify({keys: Number(keys), charts, scores});
            if (new Blob([body]).size > uploadLimit) throw new Error("Choose a smaller set of chart files.");
            const response = await fetch("/etterna-pp", {
                method: "POST", headers: {"Content-Type": "application/json"}, body, signal: active.signal
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || "PP estimates are unavailable.");
            if (active.signal.aborted || saves.get(keys) !== plays) return;
            for (const [index, estimate] of data.estimates.entries()) {
                const play = batch[index];
                if (estimate.range) {
                    play.ppRange = estimate.range;
                    play.ratings.pp = (estimate.range[0] + estimate.range[1]) / 2;
                    rated++;
                }
            }
            render();
        }
        if (saveMode.value === keys) {
            ppStatus.textContent = `Estimated osu!mania PP for ${rated} of ${plays.length} ${keys}K scores.`;
        }
        if (rated && saveMode.value === keys) {
            mode.value = keys;
            sort.value = "pp";
            filter.querySelector('[value="etterna"]').checked = true;
            results.scrollIntoView({block: "start"});
        }
    } catch (error) {
        if (!active.signal.aborted) ppStatus.textContent = error.message;
    } finally {
        if (ppRequest === active) {
            ppRequest = null;
            render();
        }
    }
});
