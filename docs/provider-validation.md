# Step 1 — Provider validation

Record the route, mode, authentication requirements, observed fields, response date, and supported refresh budget for each provider. Keep response fixtures synthetic or explicitly permitted.

| Provider | Acceptance check |
| --- | --- |
| osu!mania | Retrieve one player and their mania best scores using API v2. Confirm stable IDs, native PP, score statistics, mods, and chart retrieval. Verify OAuth ownership separately. |
| Quaver | Confirm live v2 profile and score routes for 4K, pagination, native account and play ratings, chart availability, and one native calculation fixture. |
| EtternaOnline | Confirm a supported third-party access path and whether it exposes a stable player ID, profile skillsets, score SSR, Wife score, rate, and chart key. Verify whether the corresponding chart is retrievable. |

For each provider, test one public player and one representative 4K play. Record fields that are missing or inaccessible. If EtternaOnline cannot supply live data, the hub can still link the profile and evaluate supported charts in MinaCalc.

## Live checks on November 20, 2026

- osu!mania account `2528257`: OAuth client credentials with the public scope, the mania profile endpoint, and the mania best-scores endpoint all returned HTTP 200. The profile included the stable user ID, username, PP, and global rank. The local importer stored 25 best scores and verified that chart `5203925` could be downloaded and identified as native 4K. OAuth ownership and calculator parity are still pending.
- Quaver account `5137`: The public v1 full-profile route returned HTTP 200 with an application User-Agent. Its response included a stable user ID and separate 4K and 7K stats and rank fields. The tested v2 user URL and candidate v1 best-score URLs returned HTTP 404. Confirm the documented score and chart routes before implementing score import.
- EtternaOnline account `zxuu`: The public profile page returned HTTP 404 while signed out. The cause and supported API access remain unverified. Preserve the profile link and last successful sync when a provider refresh fails.

## First comparison

- Quaver v2 `/user/5137` and `/user/5137/scores/1/best` returned HTTP 200. The best scores include native accuracy, rating, modifiers, judgements and map metadata. Published score `99476201` matches the upstream rating formula using its published chart difficulty and accuracy. The v2 single-chart download route requires authentication or a supported client credential, so native chart-to-difficulty parity remains open.
- Cached osu! beatmap `5203925` has 1,759 hits, including 478 holds. The Quaver conversion matched every lane, timestamp and hold end. MinaCalc received 1,129 grouped note rows at their native timestamps. The first scenario produced 32.85 Quaver rating at 98% and 24.78 Etterna SSR at a 93% score goal, both at 1.00×.
- The MinaCalc Rust and C ABI suites passed 16 upstream tests. Comparison with a published Etterna score remains open.
- The pinned Quaver library build reports advisories for two transitive packages. Keep calculator execution local for this milestone and resolve the dependencies before exposing it on the public host.

## Account stat cards

- Quaver v2 `/user/5137` supplies official performance rating, global rank
  and play count separately for 4K and 7K.
- The current EtternaOnline API at `https://api.etternaonline.com/api/users/{username}`
  supplies overall rating and global rank for public ranked accounts. It
  returned HTTP 200 for a public leaderboard account and HTTP 404 for
  `zxuu`. The importer preserves any prior snapshot on a failed request.

## Mode selection and automatic projections

- osu! exposes separate official 4K and 7K PP and global rank through
  `statistics.variants`. The profile selector uses the matching snapshot
  and filters both providers' play rows to the same key count.
- Quaver's documented public [single-map route](https://wiki.quavergame.com/docs/api/web)
  returned chart bytes matching the score's map MD5. The authenticated v2
  download route returned HTTP 401.
- All 25 imported osu!mania plays and 50 imported Quaver plays for this
  profile have both cross-game projections. The best-play responses
  contained only 4K plays. A synthetic 7K chart at 1.20× passed through
  rosu-pp, Quaver.API, and MinaCalc.

## Local Etterna scores and account projections

- The [Etterna client profile serializer](https://github.com/etternagame/etterna/blob/2d706147cc4bcf95a8ceb24dc4f4129be207f803/src/Etterna/Models/Misc/XMLProfile.cpp) stores rated scores in `Etterna.xml`. Local import was tested with an upstream-format fixture, including gzip and a matched native 4K conversion. No private profile file was available on the project host.
- Projected profile ratings are mode-specific. The osu!mania and Quaver estimates apply the published 0.95 weighting. Etterna uses the [client's skillset aggregation](https://github.com/etternagame/etterna/blob/2d706147cc4bcf95a8ceb24dc4f4129be207f803/src/Etterna/Singletons/ScoreManager.cpp#L874).
- The current 4K projection uses 25 osu!mania plays and 50 Quaver plays. The osu!mania variant endpoint caps the returned leaderboard pages, so the display uses an observed rank band. Quaver and Etterna have nearby public results for the projected ratings.
- Bathbot's [rank approximation manager](https://github.com/MaxOhn/Bathbot/blob/main/bathbot/src/manager/rank_pp_approx.rs) uses its cached player database beyond the official global pages. ManiaHub can refine its 4K and 7K estimates with official global ranks returned by country-filtered variant pages. At 6,089.21 PP, the live 4K sample narrowed the observed band to #25,645–25,656.

## Complete top scores and native simfiles

- The osu! best-scores API exposed 87 plays for account `2528257`. Quaver
  exposed 169 best plays for account `5137` across its official 50-score pages.
  Those counts describe best-score lists. Key modes outside 4K and 7K are
  stored by the osu! importer and are outside the current profile views.
- The native simfile indexer reproduced the published 4K key
  `X4e4a37fee6ff215da82234959c19990ee18520b1` from its official EtternaOnline pack.
  It uses Etterna's [chart key calculation](https://github.com/etternagame/etterna/blob/2d706147cc4bcf95a8ceb24dc4f4129be207f803/src/Etterna/Models/StepsAndStyles/Steps.cpp#L526)
  to match files and excludes conflicting layouts.

## Primary references

- [osu! API v2](https://osu.ppy.sh/docs/index.html)
- [rosu-pp mania performance](https://docs.rs/rosu-pp/latest/rosu_pp/mania/struct.ManiaPerformance.html)
- [Quaver API v2](https://github.com/Quaver/api-v2)
- [Quaver calculator source](https://github.com/Quaver/Quaver.API/tree/master/Quaver.API/Maps/Processors)
- [Etterna score model](https://github.com/etternagame/etterna/blob/master/src/Etterna/Models/HighScore/HighScore.cpp)
- [EtternaOnline client implementation](https://github.com/kangalio/etternaonline-api)
- [MinaCalc bindings](https://github.com/Glubus/minacalc-rs)
