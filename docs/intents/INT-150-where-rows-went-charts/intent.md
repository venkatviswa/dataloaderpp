# INT-150: Waterfall and Reasons charts on the Where rows went tab

- **Release:** to be set with Venkat (0.6.0 branch is open; follows INT-133 from 0.5.0)
- **SPEC IDs:** §5 (row lineage), §11.3 (results and reconciliation), AC-12; §2 row "Load traceability chart"
- **ADRs touched:** none
- **Size:** one to two days part-time
- **Status:** planned, waiting on Venkat's look at boards 47, 48 and 49
- **Mockup:** boards 47 (Waterfall), 48 (Reasons) and 49 (four skins) on the mockup canvas, page "Where rows went charts (Dec 26)"

## Why

Venkat, Dec 26, 2026: "Can we show a waterfall chart or sankey or provide an option for both with radio button option". Asked which the second radio button should be, he answered "Reasons". So the tab gets two views picked with radio buttons: Waterfall, which it opens on, and Reasons. No Sankey.

## Scope

- **Radio buttons.** Waterfall and Reasons above the chart, in one button group (arrow keys move between them). The tab opens on Waterfall every time.
- **Waterfall (board 47).** One falling bar per stage (Import, Prepare, Validate, Load), from the rows read to the rows committed, joined by dashed steps. The axis counts only the rows lost, because drops are small next to the totals (1,800 of 100,000 on the board): on a 0 to 100,000 axis each drop would be under 4 px. The read and committed totals and each stage's rows left are labels, never bar heights, and the axis title says "Rows lost so far". App-side stages use the warning color, Salesforce failures the danger color.
- **Small losses.** A drop that would be drawn under 4 px is drawn at 4 px, hatched, with "drawn at the smallest size" beside it. Every bar prints its exact count.
- **Under the Waterfall** today's group bars stay (INT-133): each group's count, bar, reason, and its action or where its rows are kept. Clicking or tabbing to a stage outlines it and marks its groups below.
- **Reasons (board 48).** One ranked list of why rows were lost, largest first, across all stages, building on today's groups: rank, exact count, a bar sized against the largest loss (never under 3 px), the reason with its check or error code and field, the stage, and the same action as today (Open blocked rows, Review in Advisor, Create retry table, or where the rows are kept). Ties keep stage order. This list takes the place of the group bars, because it is the same groups ranked. The stage totals stay as one line above it.
- **Kept as today.** Every row accounted for, or the unexplained group shown as its own reason; counts, reason words, codes and field names only, never a value; the figures in words for screen readers (the chart's spoken text names every stage and count, each Reasons row reads as one sentence); all four skins (board 49). High contrast also hatches Salesforce failures, so the two kinds never differ by color alone.

## Out of scope

- A Sankey chart (Venkat picked Reasons instead).
- Any change to how rows are counted at each stage, or to `dlpp trace`.
- Charts on the Profile step (histograms, missing-value bars): backlog.

## Constraints

- Painted with QPainter, as today's bars are. No new library.
- Privacy as INT-133: never a value or Salesforce's message text.
- Honest scale: the axis says what it counts, totals are labels, and any bar drawn larger than its true size says so.

## Done when

- The tab shows the radio buttons, opens on Waterfall, and switches to Reasons and back.
- The Waterfall shows the stages, counts and labels of board 47, with a 12 in 100,000 drop drawn at the smallest size and labelled.
- Reasons lists every group of the trace, largest first, with stage, count and action, and no group bars under it.
- Screen readers get each view's figures in words; all four skins draw both views.
- Unit and GUI tests, screenshot baselines for both views in Standard and Dark; full gate green.

## Open questions

- [ ] Boards 47, 48 and 49 as drawn?
- [ ] Which release?
