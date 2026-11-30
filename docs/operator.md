# ManiaHub operator guide

Run one ManiaHub instance for the shared website. Visitors use the browser.

## Run the first milestone locally

Use Python 3.10 or later. No third-party Python packages are required.
Set `OSU_CLIENT_ID` and `OSU_CLIENT_SECRET` in the environment or the ignored
`.env` file in this checkout. Import or refresh the profile from the terminal.

```sh
python3 maniahub.py import-osu --osu-id 2528257 --slug zxuu --quaver-id 5137 --etterna zxuu
python3 maniahub.py import-quaver --slug zxuu
python3 maniahub.py serve
```

The osu! and Quaver importers read the complete best-score lists exposed by
their APIs. The osu! importer also accepts an optional `--limit` for testing.
Each profile view displays its selected key mode.

Open [the local profile](http://127.0.0.1:8000/u/zxuu). The importer stores
official stats and best scores and caches charts for eligible 4K and 7K plays.
The local web server reads SQLite without contacting game services.
The 4K/7K selector changes the osu!mania and Quaver rank cards and the plays
table together. The best-plays table combines imported osu!mania and Quaver scores. Tick games
to include and sort by highest PP, Quaver rating, or Etterna SSR. Changes apply
automatically. Plays without
the selected metric appear last. Saved projections appear in the same row.
Hover over a projected value to see the assumptions. Private Etterna scores
can be imported from a local profile file.
Quaver refreshes also save official 4K and 7K account stats. Use
`python3 maniahub.py import-etterna --slug zxuu` to refresh public EtternaOnline
account rating and rank when the linked profile is available.

## Run the legacy read-only profile preview locally

Run the preview on loopback with web imports disabled to inspect profiles
from your existing development database.

```sh
python3 maniahub.py serve --host 127.0.0.1 --port 8000 --disable-local-import
```

Use the legacy server for local score and calculator development. It
serves the profiles stored in the SQLite database. The planned public
service uses the private comparison mode described in the README.
Do not point a public tunnel at the legacy server.

## Import a private Etterna profile

On the local profile page, choose your key mode and click **Upload Etterna
save** on the Etterna card. Select `Etterna.xml` or `Etterna.xml.gz` from
Etterna's `Save/LocalProfiles/<profile-id>/` directory. The page imports
your scores and replaces the picker with the account stats. Use the mode
that matches your save, since the file lacks per-score key counts.

The picker is available in the local preview. Use `serve --disable-local-import` for a read-only preview.
Add profile ownership checks and production serving before enabling uploads
on the public website. The CLI remains
available for bulk chart pairing or updating an existing import.

```sh
python3 maniahub.py import-etterna --slug zxuu --keys 4 --local-profile /path/to/Etterna.xml
python3 maniahub.py refresh-ranks --slug zxuu
```

The local import saves normalized score fields in SQLite and discards the
uploaded file. It uses no password or cookies. The browser upload refreshes
the projected rank using public EtternaOnline leaderboard data.
It keeps a valid rated play per chart and rate, preferring current-version
scores eligible for the Etterna skillset aggregate. Store the source file
outside the repository or in the ignored `data/` directory. Imported rows
are visible on the hub profile, so keep the instance private if the scores
should stay private.

The XML contains scores and chart keys. The local profile editor can
select a `Songs` folder or extracted pack on the browser's device.
It sends batches of native chart files, retains converted matches only
for that profile, and recalculates the selected mode. Audio, artwork,
and files unrelated to chart parsing stay on the device.

Operators can also index an Etterna `Songs` folder or extracted packs
already on the host.

```sh
python3 maniahub.py index-etterna-charts --songs /path/to/Etterna/Songs --slug zxuu
```

The indexer reads native `.sm` and `.ssc` files, calculates Etterna chart
keys, and stores matching 4K and 7K layouts in SQLite. Omit `--slug` to
build a shared catalog for future imports. It reads simfiles without loading
audio. Unsupported timing or note types and ambiguous key matches stay
unpaired. For verified conversions supplied by the operator, the fallback
directory is `data/etterna-charts/`, configurable with
`serve --etterna-charts-dir /path/to/library`.

Uploading a save checks this library immediately. **Recalculate profile**
checks the library again, fills missing osu!mania and Quaver projections for
all imported plays in the selected mode, and updates the projected ranks.
The command-line importer still accepts an explicit `--charts-dir` for bulk
maintenance. EtternaOnline's public chart metadata does not supply the note
and timing data needed for these calculations.

Etterna-to-osu!mania and Etterna-to-Quaver projections also require tap and
hold judgements from the XML. Use **Update Etterna save** to add them to
an existing import. ManiaHub fits plausible target judgement counts to the
Wife3 accuracy and source judgement windows. **Add Etterna replays** accepts
`Save/ReplaysV2` and uses matching tap offsets. The app checks those offsets
against the imported score and stores only the derived judgement counts.

Both methods model hold releases from the saved outcomes. The table shows
the midpoint of a judgement-based estimate or the value calculated from
replay timing. The same value is used for sorting and account totals.
It leaves the value blank when the score and chart counts
cannot be reconciled. Rebuild the Rust osu! calculator when upgrading from
a version that only accepted chart and rate.

## Projected account ratings and ranks

The cards estimate performance for the selected key mode using native
ratings and score-based estimates, independent of the plays table's source
filters. osu! and Quaver use 0.95 weighting with the best value per known chart layout.
Where a native baseline is available, the estimate adds the change in
weighted rating from the imported pool to the official total. This estimates
the effect of adding plays while retaining the contribution from history
outside the import. Etterna aggregates each of the seven skillsets and
averages them, using up to two rated plays at distinct rates per chart.

Score-based projections are treated as eligible hypothetical plays.
The estimates depend on imported score coverage, the basis for each
cross-game value, and which chart layouts can be matched. `refresh-ranks` samples public
leaderboard pages, records the observed rank or range, and leaves scores
on the host. It uses osu!mania and Quaver's mode-specific leaderboards and
Etterna's 4K leaderboard. For osu!mania placements outside the global
leaderboard's displayed pages, it also checks global ranks returned by
the country-filtered variant leaderboards.
The bundled server is for local development.

## Chart-free Etterna estimates

The browser estimates PP and Quaver rating from SSR using
`etterna-rating-model.json`. The bundled model fits 238 public 4K scores
with native and chart-calculated ratings. The table displays the fitted
estimate rounded to the nearest 5 PP or 1 Quaver rating point. A marker
identifies SSR outside the training span. The 7K preview uses the same
4K reference. Chart-backed PP estimates take precedence when available.
The model file records the 10th and 90th percentiles of prediction errors
from five chart-grouped folds as calibration diagnostics.

To regenerate the calibration from a database with the public score
imports and matching MinaCalc v527 projections, run:

```sh
python3 scripts/calibrate_etterna_ratings.py data/maniahub.sqlite3 > etterna-rating-model.json
```

## Configure automatic chart comparisons

The import commands calculate projections after saving the native scores.
They reuse completed osu!mania and Quaver source calculations by score,
chart hash, rate, recorded inputs, and calculator version. The Quaver
calculator and MinaCalc v527 use the source accuracy. The 4K osu!mania SSR
estimate uses MinaCalc v505 with an accuracy goal estimated from the recorded
judgements and native OD windows. Both MinaCalc adapters receive tap and hold
starts as chord masks. Quaver-to-osu! uses rosu-pp with lazer
scoring and OD 8. It maps the six recorded Quaver judgement counts by tier
and requires their total to match the converted chart. These calculations
use the play's speed mod when supported. Plays with unsupported chart-changing mods retain their native
rating. Quaver chart downloads must match the score's map hash.

Use .NET 8 with [Quaver.API](https://github.com/Quaver/Quaver.API) checked out
at `14f39cc9331d025470aa153a96fa33c130fe8e15`. Build the adapter.

```sh
dotnet build calculators/quaver -p:QuaverSource=/absolute/path/to/Quaver.API -o data/calculators/quaver
```

Use [minacalc-rs](https://github.com/Glubus/minacalc-rs) checked out at
`99a9d6a2995e57f9e134b2175aecc337fbb80efd`. Build its native Python backend
with Rust, C++20 and libclang. From that upstream checkout, run
`cargo build --locked --release -p minacalc-bindings`.

Build the osu! projection adapter from ManiaHub.

```sh
cargo build --locked --release --manifest-path calculators/osu/Cargo.toml
install calculators/osu/target/release/maniahub-osu data/calculators/maniahub-osu
```

For the 4K osu!mania to Etterna timing projection, extract the
[Etterna v0.72.3 source](https://github.com/etternagame/etterna/archive/9a0b9fb94ea0c1f4d24b707bd00fad24d94d22ec.tar.gz)
and build the separate calculator with a C++17 compiler.

```sh
python3 calculators/mina0723/build.py /path/to/extracted/etterna
```

The adapter writes `data/calculators/libmaniahub-mina0723.so`. Set
`MANIAHUB_MINA0723` to use a library at another path. ManiaHub checks that the
library reports MinaCalc v505. The build uses the upstream calculation defaults
and omits the game's XML parameter editor.

For MinaCalc, place the upstream `minacalc` Python package directory and
`libminacalc_bindings.so` in `data/calculators/mina`. You can also set
`PYTHONPATH` and `MINACALC_LIBRARY_PATH` to point directly to the builds.
The Quaver adapter uses the system `dotnet` or a runtime under
`data/calculators/dotnet`. Override its paths with `MANIAHUB_DOTNET` and
`MANIAHUB_QUAVER_DLL` if needed. For the osu! worker, use
`MANIAHUB_OSU_CALCULATOR` to override the default binary path.

Run the import commands again to backfill an existing profile. Both the
chart cache and calculated values stay in SQLite. Test chart conversion and
sorting with `python3 -m unittest discover -s tests`.

## First release

A shareable profile links public game accounts and shows official ratings, ranks where available, and sync times. A player can open a supported 4K play and evaluate its chart in the other games at explicit target scoring settings. A source score such as 200 pp stays visible alongside the projections.

Public profile links are unverified until the hub can prove ownership through a provider-supported flow. Projected account ratings use the available imported scores and leaderboard coverage.

## Architecture and storage

The preview uses Python for the server and imports, SQLite for storage, Rust for the osu! calculator, MinaCalc bindings for Etterna, and .NET for Quaver. Use persistent storage and HTTPS for the hosted service. The original Rust/Axum backend plan is a separate migration.

| Data | Storage |
| --- | --- |
| Hub profiles and external links | SQLite stores profile slugs, provider IDs, and public profile links. Ownership and visibility controls are upcoming. |
| Native ratings and scores | SQLite stores provider values, modes, source IDs, timestamps, rates, mods, and native scoring fields. |
| Charts | SQLite indexes format, source, and content hash. A bounded disk cache holds permitted chart files. |
| Projections | SQLite stores inputs and results keyed by chart hash, target rules, calculator version, and conversion version. |
| Refresh jobs | The preview runs imports and recalculation directly. Persistent jobs are upcoming. |
| Credentials and backups | Deployment secrets and database backups are managed on the host. |

Profile views read cached data. Provider imports store the last successful data and reuse saved chart calculations.

## Milestones

1. [Validate provider access](provider-validation.md).
2. Build the native profile hub and independent refresh jobs.
3. Verify one 4K osu!mania play through both target calculators and show the assumptions next to the results.
4. Validate reverse directions and document unsupported charts and mods.
5. Deploy a tagged release and test backup restoration.

Commit source, migrations, lockfiles, deployment configuration, and synthetic or permitted test fixtures. Keep runtime data, chart caches, credentials, and raw provider responses outside version control. Use reviewed changes on main and tag deployed releases.
