# ManiaHub — Compare Rhythm Game Scores in One Browser Tab

## Project overview

I built ManiaHub to make it easier for rhythm game players to compare scores
from osu!mania, Quaver, and Etterna in one place. My goal is to host ManiaHub on
my own server so players can use it in a browser any time without installing
anything.

[What you can do](#what-you-can-do) · [How it works](#how-the-comparison-works) · [Local preview](#run-the-local-preview) · [Next steps](#next-steps)

![ManiaHub's score comparison table with 4K selected](docs/local-preview.png)

*ManiaHub’s local preview showing sample score comparisons with the 4K filter selected.*

## What you can do

The local preview lets players look up public scores, switch between 4-key and
7-key charts, filter by game, and sort plays by osu!mania PP, Quaver rating, or
Etterna SSR. Players can also open an Etterna save in the browser to see their
original scores and automatic PP and Quaver rating estimates from their SSR.
Those estimates use a public 4K reference sample. The save stays on their device.

## How the comparison works

ManiaHub displays each game's original ratings alongside cross-game
calculations when the required inputs are available. The calculations use the
chart, recorded playback rate, and score inputs. Quaver rating uses recorded
accuracy, while osu!mania PP uses judgement counts.
For 4K osu!mania plays, ManiaHub estimates Etterna SSR using the MAX-to-300
ratio, the chart's OD timing windows, and MinaCalc from Etterna 0.72.3. It uses
the recorded mod rate, adjusts short vibro sections, and excludes sustained
vibro charts. The table rounds displayed accuracy to two decimal places. The
calculators use the full recorded precision.

The local server fetches public scores on demand and discards each comparison
database after building the response. It uses the host's configured osu!
credentials and calculator adapters.

## Next steps

My next milestone is to deploy the browser app on my own server so players can
use it around the clock. The current release is a local preview.

## Run the local preview

For provider credentials and calculator setup, see the operator guide below.

```sh
python3 maniahub.py serve --private --port 8010
```

1. Open [the local preview](http://127.0.0.1:8010).
2. Enter a username or profile link for any game and select **Compare**.
3. Choose **4K** or **7K**, select the games to show, and choose a sort order.
4. To view your original Etterna scores, select a key mode under **Private
   Etterna save** and open your `Etterna.xml` or `Etterna.xml.gz` file.

- [Operator setup and maintenance](docs/operator.md)
- [Provider and calculator validation](docs/provider-validation.md)
