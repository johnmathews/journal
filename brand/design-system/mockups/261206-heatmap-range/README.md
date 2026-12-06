# Writing Consistency: a range wider than the tile

**Question:** how the Writing Consistency heatmap draws a range that needs more weeks than the tile holds (today a half-width tile holds 31 weeks of 18px cells, so "Last year" clips its newest 22 weeks and "All time" shows only what fits). Colours, legend, tooltips and the tile stay as they are.

**Status:** decided (B), 2026-12-06

**Link:** https://claude.ai/artifact/2zBbVp3W412Hx2XnmeA4B2

## Options

- **B.** Shrink the cells to fit, from 18px down to a 10px floor; below the floor, scroll, opening at the newest week. (Recommended: a year fits a half-width desktop tile with nothing hidden, and only multi-year ranges and phones scroll.)
- **A.** Keep 18px cells; a wider range scrolls sideways inside the tile, opening at the newest week, day labels pinned.
- **C.** Keep 18px cells and draw only the newest weeks that fit; the subtitle says how many months it shows and that the tile is too narrow for the rest.

A and B: the subtitle names the range drawn ("over the last 12 months", "since January 2026"), and a fade marks the edge with more weeks beyond it.

## Decision

**B**, picked by the owner on 2026-12-06 ("B: shrink, then scroll"). Recorded in
`project/foundations.md` § Decisions.

## Rounds

- **1, 2026-12-06:** the first options.
