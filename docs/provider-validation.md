# Step 1 — Provider validation

Production checks are pending. Record the route, mode, authentication requirements, observed fields, response date, and supported refresh budget for each provider. Keep response fixtures synthetic or explicitly permitted.

| Provider | Acceptance check |
| --- | --- |
| osu!mania | Retrieve one player and their mania best scores using API v2. Confirm stable IDs, native PP, score statistics, mods, and chart retrieval. Verify OAuth ownership separately. |
| Quaver | Confirm live v2 profile and score routes for 4K, pagination, native account and play ratings, chart availability, and one native calculation fixture. |
| EtternaOnline | Confirm a supported third-party access path and whether it exposes a stable player ID, profile skillsets, score SSR, Wife score, rate, and chart key. Verify whether the corresponding chart is retrievable. |

For each provider, test one public player and one representative 4K play. Record fields that are missing or inaccessible. If EtternaOnline cannot supply live data, the hub can still link the profile and evaluate supported charts in MinaCalc.

## Primary references

- [osu! API v2](https://osu.ppy.sh/docs/index.html)
- [rosu-pp mania performance](https://docs.rs/rosu-pp/latest/rosu_pp/mania/struct.ManiaPerformance.html)
- [Quaver API v2](https://github.com/Quaver/api-v2)
- [Quaver calculator source](https://github.com/Quaver/Quaver.API/tree/master/Quaver.API/Maps/Processors)
- [Etterna score model](https://github.com/etternagame/etterna/blob/master/src/Etterna/Models/HighScore/HighScore.cpp)
- [EtternaOnline client implementation](https://github.com/kangalio/etternaonline-api)
- [MinaCalc bindings](https://github.com/Glubus/minacalc-rs)
