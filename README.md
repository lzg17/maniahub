# ManiaHub

ManiaHub is a browser-based profile hub for osu!mania, Quaver, and Etterna. A shareable profile brings official ratings, projected rankings, and best plays together across the three games.

## Use the hub

1. Find a player from the home page or open their shared profile link.
2. Choose **4K** or **7K** beside the player's name.
3. Filter **Best plays** by game and sort by PP, Quaver rating, or Etterna SSR.
4. Hover over a projected number to see the calculation assumptions.

The accuracy column preserves source precision. osu!mania Classic plays
use Classic judgement accuracy, with the modern API value on hover.

In the current preview, the profile operator can upload an Etterna save from the Etterna card. **Recalculate profile** then checks all imported plays for that mode and refreshes the projected account ratings and ranks. Etterna plays retain their native SSR when the site lacks the source chart needed for another game's calculator.

The hub reads every best-score page the providers expose. The plays table
shows the selected key mode. In the local preview, after importing your
Etterna save, choose your **Etterna Songs folder** from the Etterna card.
ManiaHub matches native charts and fills in the other ratings automatically.

Cross-game calculations use the chart, recorded play rate, and score inputs.
Quaver ratings and Etterna SSR use the recorded source accuracy. osu!mania
PP uses judgement counts. For Etterna plays, use **Update Etterna save** to
import counts and add your **ReplaysV2** folder for estimates based on
recorded tap timing.

## Hosting

The project is intended to run as one shared website. Visitors use it in their browser. The private preview is working, and public profile creation, ownership checks, and deployment are upcoming milestones.

- [Operator setup and maintenance](docs/operator.md)
- [Provider and calculator validation](docs/provider-validation.md)
