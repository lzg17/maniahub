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
