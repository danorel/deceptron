"""Progress of the plan, counted from its checklists so it never disagrees with them.

Each stage section of docs/plan.md ("### A · ...") holds checkboxes. The progress block
shows, per stage and for the required stages together, how many are ticked, as a bar.
Optional stages are shown but left out of the total.
"""

from deceptron.core.progress import build_bar, build_progress_block, count_stages

# ---- Constants ----
PLAN = """# Plan

<!-- progress:start -->
old block
<!-- progress:end -->

### A · Catch up
- [x] one
- [ ] two

### E · Package (optional)
- [ ] three

### F · Train (required)
- [x] four
- [x] five
- [ ] six
      continued line, not a box
"""


# ---- Counting boxes per stage ----
def test_boxes_are_counted_per_stage():
    # in:  a plan with stages A (1 of 2), E optional (0 of 1), F (2 of 3)
    # out: (letter, name, done, total, optional) for each, in order
    assert count_stages(PLAN) == [("A", "Catch up", 1, 2, False), ("E", "Package", 0, 1, True),
                                  ("F", "Train", 2, 3, False)]


# ---- The bar ----
def test_bar_shows_the_share_in_ten_blocks():
    # in:  3 of 5
    # out: six full blocks of ten and "60%"
    assert build_bar(3, 5) == "██████░░░░ 60%"


# ---- The block replaces the old one between the markers ----
def test_block_counts_required_stages_only_in_the_total():
    # in:  the plan above
    # out: the old block is replaced; the total is 3 of 5 required boxes (A and F), E listed as optional
    new = build_progress_block(PLAN)
    assert "old block" not in new and "<!-- progress:start -->" in new
    assert "| **Required stages** | 3 / 5 | ██████░░░░ 60% |" in new
    assert "| E · Package (optional) | 0 / 1 |" in new
