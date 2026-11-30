# ManiaHub

## Project overview

I built ManiaHub to make it easier for rhythm game players to compare scores
from osu!mania, Quaver, and Etterna in one place. My goal is to host ManiaHub on
my own server so players can use it in a browser any time without installing
anything.

![ManiaHub's score comparison table with 4K selected](docs/local-preview.png)

*ManiaHub’s local preview showing sample score comparisons with the 4K filter selected.*

## Current result and next steps

The local preview lets players look up public scores, switch between 4-key and
7-key charts, filter by game, and sort plays by osu!mania PP, Quaver rating, or
Etterna SSR. Players can also open an Etterna save in the browser to see their
original scores. The save stays on their device.

My next milestone is to deploy the browser app on my server and keep it
available around the clock. The preview can estimate osu!mania PP from a matching Etterna chart and the
judgement data in a local save. Without charts, imported Etterna scores get
rough PP and Quaver rating ranges from their SSR using a public 4K reference
sample. The imported save stays in the browser.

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

## Run the local preview

```sh
python3 maniahub.py serve --private --port 8010
```

1. Open [the local preview](http://127.0.0.1:8010).
2. Enter a username or profile link for any game and select **Compare**.
3. Choose **4K** or **7K**, select the games to show, and choose a sort order.
4. To view your original Etterna scores, select a key mode under **Private
   Etterna save** and open your `Etterna.xml` or `Etterna.xml.gz` file.
5. To refine the PP estimate without a replay, choose the original `.sm` or
   `.ssc` chart files and select **Refine PP with charts**. You can also use charts already in the
   server's library. This sends chart keys, rates, and judgement data needed
   for the estimate. Plays at 0.75×, 1.00×, and 1.50× are eligible.

- [Operator setup and maintenance](docs/operator.md)
- [Provider and calculator validation](docs/provider-validation.md)
