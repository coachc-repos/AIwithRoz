"""Smart-cut rules shared by the review shorten prompt and the shorten client.

Recap bridges and the first definition of a concept are kept. They feed the
chapter-recap and comprehension features. The word budget is reached by
cutting extra examples, redundant sentences, and other low-signal lines
before any tightening.

The old rule 1 cut recap bridges. The old rule 3 cut first-use definitions
and 101-level framing. Both of those cuts are relaxed here.
"""

SMART_CUTTING_RULES = """SMART CUTTING RULES (apply in order, stop when the target is reached):

KEEP these, even when the script is still over the word budget. Do not spend the budget on them:
- RECAP BRIDGES. Keep the opening transition at the start of every chapter after chapter 1: the lines that recap what was just covered before the new topic (for example "Now that we've covered…"). Do not delete that bridge and do not make the chapter jump straight into the new content.
- FIRST-USE CONCEPT DEFINITIONS. The first time a concept is explained, keep that definition, including a short 101-level gloss. A later restatement of the same definition may be cut. Do not assume the viewer already knows a term the script has not defined yet.

NEVER let the Host say the word "chapter" (the creator, 2026-12-08). Where a Host line says it ("chapter five covers that", "in the next chapter", "the test from chapter one"), reword that line: "I cover that later in this video", "that comes next", "the test from the start of this video". Typed "Heading: Chapter N -" lines stay as they are.

Reach the word budget with the cuts below, in this order, and stop as soon as the target is reached:
1. Cut EXTRA EXAMPLES of the same concept. If a point is illustrated with two or three examples that make the same case, keep the strongest ONE and delete the others.
2. Cut REDUNDANT SENTENCES that repeat a point already made in the same chapter and add no new fact, name, number, or action.
3. Cut VAGUE / HIGH-LEVEL claims that do not move the argument forward. Keep specific, named, numeric, or actionable statements. Drop generic filler such as "AI is transforming everything".
4. Collapse DUPLICATE LISTS. Keep at most ONE detailed enumerated list per chapter (for example one full "steps to do X" list). Any later list that covers similar ground becomes a one-line summary. Always preserve at least one detailed actionable list in the script.
5. Cut FILLER and TRANSITIONAL HEDGES inside Host: blocks ("As I mentioned", "Like we said before", "Basically", "Essentially", "At the end of the day").
6. Only after rules 1-5 are exhausted, lightly tighten the remaining Host: prose for concision without removing meaning, a recap bridge, or a first-use definition.
7. A REPEATED definition (the second or later statement of a concept already defined in this script) may be cut. The first definition stays. A recap bridge is never a candidate for this rule.
"""
