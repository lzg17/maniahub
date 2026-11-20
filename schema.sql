PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS profiles (
    slug TEXT PRIMARY KEY,
    osu_id INTEGER NOT NULL UNIQUE,
    username TEXT NOT NULL,
    pp REAL,
    global_rank INTEGER,
    synced_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profile_links (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ('quaver', 'etterna')),
    handle TEXT NOT NULL,
    PRIMARY KEY (profile_slug, provider)
);

CREATE TABLE IF NOT EXISTS osu_variant_stats (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    key_count INTEGER NOT NULL CHECK (key_count IN (4, 7)),
    pp REAL,
    global_rank INTEGER,
    PRIMARY KEY (profile_slug, key_count)
);

CREATE TABLE IF NOT EXISTS linked_profile_stats (
    profile_slug TEXT NOT NULL,
    provider TEXT NOT NULL,
    handle TEXT NOT NULL,
    mode TEXT NOT NULL,
    rating REAL,
    global_rank INTEGER,
    play_count INTEGER,
    synced_at TEXT NOT NULL,
    PRIMARY KEY (profile_slug, provider, mode),
    FOREIGN KEY (profile_slug, provider) REFERENCES profile_links(profile_slug, provider) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS osu_scores (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    score_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    beatmap_id INTEGER,
    title TEXT,
    difficulty TEXT,
    key_count INTEGER,
    accuracy REAL,
    pp REAL,
    mods TEXT NOT NULL,
    statistics TEXT NOT NULL,
    played_at TEXT,
    PRIMARY KEY (profile_slug, score_id)
);

CREATE TABLE IF NOT EXISTS native_score_accuracy (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ('osu', 'quaver', 'etterna')),
    key_count INTEGER NOT NULL,
    score_key TEXT NOT NULL,
    percent TEXT NOT NULL,
    PRIMARY KEY (profile_slug, provider, key_count, score_key)
);

CREATE TABLE IF NOT EXISTS osu_charts (
    beatmap_id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL,
    content BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS quaver_scores (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    quaver_id INTEGER NOT NULL,
    score_id INTEGER NOT NULL,
    map_id INTEGER,
    title TEXT,
    difficulty TEXT,
    key_count INTEGER NOT NULL CHECK (key_count IN (4, 7)),
    accuracy REAL,
    rating REAL,
    PRIMARY KEY (profile_slug, score_id)
);

CREATE TABLE IF NOT EXISTS quaver_score_charts (
    profile_slug TEXT NOT NULL,
    score_id INTEGER NOT NULL,
    map_md5 TEXT NOT NULL,
    rate REAL,
    PRIMARY KEY (profile_slug, score_id),
    FOREIGN KEY (profile_slug, score_id) REFERENCES quaver_scores(profile_slug, score_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quaver_score_judgements (
    profile_slug TEXT NOT NULL,
    score_id INTEGER NOT NULL,
    counts TEXT NOT NULL,
    PRIMARY KEY (profile_slug, score_id),
    FOREIGN KEY (profile_slug, score_id) REFERENCES quaver_scores(profile_slug, score_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS score_recalculations (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ('osu', 'quaver')),
    score_id INTEGER NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('pp', 'quaver', 'etterna')),
    chart_sha256 TEXT NOT NULL,
    rate REAL NOT NULL,
    input TEXT NOT NULL,
    calculator_version TEXT NOT NULL,
    rating REAL NOT NULL,
    skillsets TEXT,
    PRIMARY KEY (profile_slug, provider, score_id, target)
);

CREATE TABLE IF NOT EXISTS quaver_charts (
    map_md5 TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    content BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS quaver_projections (
    chart_sha256 TEXT NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('pp', 'etterna')),
    rate REAL NOT NULL CHECK (rate > 0),
    goal REAL NOT NULL CHECK (goal BETWEEN 0 AND 1),
    calculator_version TEXT NOT NULL,
    conversion_version TEXT NOT NULL,
    rating REAL NOT NULL CHECK (rating >= 0),
    PRIMARY KEY (chart_sha256, target, rate, goal, calculator_version, conversion_version)
);

CREATE TABLE IF NOT EXISTS etterna_local_stats (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    key_count INTEGER NOT NULL CHECK (key_count IN (4, 7)),
    rating REAL,
    play_count INTEGER NOT NULL,
    PRIMARY KEY (profile_slug, key_count)
);

CREATE TABLE IF NOT EXISTS etterna_scores (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    key_count INTEGER NOT NULL CHECK (key_count IN (4, 7)),
    score_key TEXT NOT NULL,
    chart_key TEXT NOT NULL,
    title TEXT,
    difficulty TEXT,
    accuracy REAL,
    rate REAL NOT NULL CHECK (rate > 0),
    ssr REAL NOT NULL,
    skillsets TEXT,
    chart_sha256 TEXT,
    PRIMARY KEY (profile_slug, key_count, score_key)
);

CREATE TABLE IF NOT EXISTS etterna_projections (
    chart_sha256 TEXT NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('pp', 'quaver')),
    rate REAL NOT NULL CHECK (rate > 0),
    goal REAL NOT NULL CHECK (goal BETWEEN 0 AND 1),
    calculator_version TEXT NOT NULL,
    conversion_version TEXT NOT NULL,
    rating REAL NOT NULL CHECK (rating >= 0),
    PRIMARY KEY (chart_sha256, target, rate, goal, calculator_version, conversion_version)
);

CREATE TABLE IF NOT EXISTS etterna_score_inputs (
    profile_slug TEXT NOT NULL,
    key_count INTEGER NOT NULL,
    score_key TEXT NOT NULL,
    evidence TEXT NOT NULL,
    PRIMARY KEY (profile_slug, key_count, score_key),
    FOREIGN KEY (profile_slug, key_count, score_key)
        REFERENCES etterna_scores(profile_slug, key_count, score_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS etterna_score_estimates (
    profile_slug TEXT NOT NULL,
    key_count INTEGER NOT NULL,
    score_key TEXT NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('pp', 'quaver')),
    chart_sha256 TEXT NOT NULL,
    estimate_low REAL NOT NULL,
    estimate_high REAL NOT NULL,
    basis TEXT NOT NULL,
    model_version TEXT NOT NULL,
    calculator_version TEXT NOT NULL,
    PRIMARY KEY (profile_slug, key_count, score_key, target),
    FOREIGN KEY (profile_slug, key_count, score_key)
        REFERENCES etterna_scores(profile_slug, key_count, score_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS etterna_replay_taps (
    profile_slug TEXT NOT NULL,
    score_key TEXT NOT NULL,
    judgements TEXT NOT NULL,
    PRIMARY KEY (profile_slug, score_key),
    FOREIGN KEY (profile_slug) REFERENCES profiles(slug) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS etterna_chart_files (
    sha256 TEXT PRIMARY KEY,
    content BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS etterna_chart_catalog (
    key_count INTEGER NOT NULL CHECK (key_count IN (4, 7)),
    chart_key TEXT NOT NULL,
    chart_sha256 TEXT REFERENCES etterna_chart_files(sha256),
    PRIMARY KEY (key_count, chart_key)
);

CREATE TABLE IF NOT EXISTS etterna_uploaded_charts (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    key_count INTEGER NOT NULL CHECK (key_count IN (4, 7)),
    chart_key TEXT NOT NULL,
    chart_sha256 TEXT REFERENCES etterna_chart_files(sha256),
    PRIMARY KEY (profile_slug, key_count, chart_key)
);

CREATE TABLE IF NOT EXISTS chart_layouts (
    chart_sha256 TEXT PRIMARY KEY,
    layout_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projection_skillsets (
    chart_sha256 TEXT NOT NULL,
    rate REAL NOT NULL,
    calculator_version TEXT NOT NULL,
    conversion_version TEXT NOT NULL,
    skillsets TEXT NOT NULL,
    PRIMARY KEY (chart_sha256, rate, calculator_version, conversion_version)
);

CREATE TABLE IF NOT EXISTS projected_ranks (
    profile_slug TEXT NOT NULL REFERENCES profiles(slug) ON DELETE CASCADE,
    key_count INTEGER NOT NULL CHECK (key_count IN (4, 7)),
    game TEXT NOT NULL CHECK (game IN ('osu', 'quaver', 'etterna')),
    rating REAL NOT NULL,
    first_rank INTEGER NOT NULL,
    last_rank INTEGER,
    sampled_at TEXT NOT NULL,
    PRIMARY KEY (profile_slug, key_count, game)
);

CREATE TABLE IF NOT EXISTS projections (
    chart_sha256 TEXT NOT NULL,
    target TEXT NOT NULL CHECK (target IN ('quaver', 'etterna')),
    rate REAL NOT NULL CHECK (rate > 0),
    goal REAL NOT NULL CHECK (goal BETWEEN 0 AND 1),
    calculator_version TEXT NOT NULL,
    conversion_version TEXT NOT NULL,
    rating REAL NOT NULL CHECK (rating >= 0),
    PRIMARY KEY (chart_sha256, target, rate, goal, calculator_version, conversion_version)
);
