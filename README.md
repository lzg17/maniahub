# ManiaHub

ManiaHub compares plays across osu!mania, Quaver, and Etterna in one
browser tab. It displays native ratings alongside cross-game calculations.

## Private comparison preview

Run locally from your checkout:

```sh
python3 maniahub.py serve --private --port 8010
```

1. Open [the local preview](http://127.0.0.1:8010).
2. Enter a username or profile link for any game and select **Compare**.
3. Choose **4K** or **7K**, select games to show, and sort by PP, Quaver rating,
   or Etterna SSR.
4. For private Etterna data, select your key mode and open your
   `Etterna.xml` or `Etterna.xml.gz` to see its native scores.

The server fetches public provider data on demand and discards each
comparison database after building the response. There are no saved
profile pages, accounts, or profile directory in this mode. The host
uses its configured osu! credentials and calculator adapters. The
Etterna save stays in the browser.

Cross-game calculations use the chart, recorded rate, and score inputs.
Quaver rating and Etterna SSR use recorded accuracy. osu!mania PP uses
judgement counts. The display rounds accuracy to two decimal places
while the calculators use the full recorded precision.

## Deployment status

Keep this preview local. Browser-side Songs and ReplaysV2 matching and
cross-game calculations for private Etterna plays are still in development.
The legacy server and SQLite importer remain available for local calculator
development.

- [Operator setup and maintenance](docs/operator.md)
- [Provider and calculator validation](docs/provider-validation.md)
