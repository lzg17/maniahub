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
