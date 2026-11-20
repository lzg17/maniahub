# Mania Profile Hub

A self-hosted profile hub for osu!mania, Quaver, and Etterna.

## Run the first milestone locally

Use Python 3.10 or later. No third-party Python packages are required.
Set `OSU_CLIENT_ID` and `OSU_CLIENT_SECRET` in the environment or the ignored
`.env` file in this checkout. Import or refresh the profile from the terminal.

```sh
python3 maniahub.py import-osu --osu-id 2528257 --slug zxuu --quaver-id 5137 --etterna zxuu
python3 maniahub.py serve
```

Open [the local profile](http://127.0.0.1:8000/u/zxuu). The importer stores
official stats and best scores and attempts to cache a native 4K chart.
The local web server reads SQLite without contacting game services.
Quaver and Etterna cards show their linked profiles while stats are pending.
The bundled server is for local development.

## First release

A shareable profile links public game accounts and shows official ratings, ranks where available, and sync times. A player can open a supported 4K play and evaluate its chart in the other games at explicit target scoring settings. A source score such as 200 pp stays visible alongside the projections.

Public profile links are unverified until the hub can prove ownership through a provider-supported flow. Projected account ratings follow once target aggregation and score coverage have been validated.

## Architecture and storage

The proposed deployment uses Rust and Axum for server-rendered pages, SQLite on a persistent volume, and an internal .NET process for the Quaver calculator. Run the app behind an HTTPS reverse proxy. Use rosu-pp and MinaCalc from Rust, with bounded background work for polling and calculations.

| Data | Storage |
| --- | --- |
| Hub profiles and external links | SQLite stores owners, visibility, slugs, provider IDs, and verification state. |
| Native ratings and scores | SQLite stores provider values, modes, source IDs, timestamps, rates, mods, and native scoring fields. |
| Charts | SQLite indexes format, source, and content hash. A bounded disk cache holds permitted chart files. |
| Projections | SQLite stores inputs and results keyed by chart hash, target rules, calculator version, and conversion version. |
| Refresh jobs | SQLite stores job status, retry times, and the last successful sync. |
| Credentials and backups | Deployment secrets and database backups are managed on the host. |

The public profile reads cached data. Provider adapters refresh independently with backoff, deduplication, and per-provider request budgets. Each card retains its last good result when a provider fails.

## Milestones

1. [Validate provider access](docs/provider-validation.md).
2. Build the native profile hub and independent refresh jobs.
3. Verify one 4K osu!mania play through both target calculators and show the assumptions next to the results.
4. Validate reverse directions and document unsupported charts and mods.
5. Deploy a tagged release and test backup restoration.

Commit source, migrations, lockfiles, deployment configuration, and synthetic or permitted test fixtures. Keep runtime data, chart caches, credentials, and raw provider responses outside version control. Use reviewed changes on main and tag deployed releases.
