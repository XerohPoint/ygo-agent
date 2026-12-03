# Edison search distillation, third attempt: the rule of the loop pilot

*Written and committed on December 3, 2026, before any game of the pilot was played. This file is frozen: the
result is reported in [edison-distill3.md](edison-distill3.md).*

## The question

One round of training on what the search found moved a network about 3.5 points against the network it started
from, and no change to the labels or the training lifted that ([first attempt](edison-distill.md),
[second attempt](edison-distill2.md)). A second round, from labels of the improved network, added 1.2 points head to
head and 1.9 against the starting network. A loop is many rounds. **Do further rounds keep adding at a useful rate,
or does the gain fade?**

All strength here is against these networks, which are weak pilots. Nothing here is a statement about human play.

## What is run

The search, the target and the training are the second round's, and nothing is chosen on the way.

- **Start:** round two, the set `second` of the second attempt, first training run (networks `n30…`). Round one is
  the variant `lead-b30` (`n20…`).
- **Five rounds, 3 to 7.** In round R, the search (64 rollouts, depth 48, 4 candidates, margin 1, the binary that
  records every compared option) is run on the networks of round R−1 for two layers of 840 games: in one the search
  plays one seat against the same network without it; in the other two networks play and the search watches one
  seat. Which network a list pair falls to moves on by one each round. Each network of round R−1 is then trained on
  its own rows of those two layers: lead target, beta 30, learning rate 3e-4, four epochs, no held-out layer, one
  training run. The result is round R.
- **No game without search is played before the final block.** No round is scored, kept, dropped or repeated on what
  it does. Round 7 is the candidate whatever the trainings' own figures say.
- **Failures.** A game whose worker was killed (the machine paused, or the binary's one-hour limit) is played again
  on the same seed, once, and listed. A step that fails for a technical reason is run again as it was, and that is
  reported. If a round cannot be completed as written here (more than 1% of a layer's games lost, or a training that
  refuses its rows), the pilot stops, there is **no verdict**, and what was trained is reported as development.
- **The final block,** played once after round 7 is trained, by the pinned binary, without search: eight blocks of
  420 seeds (95500000, 95510000, … 95570000), every ordered pair of the training lists, both seats, three networks:
  20,160 games a group. The groups: every round 1 to 7 against the sealed network; every round 2 to 7 against the
  round before it; round 7 against round 2; round 7 against round 4.

## The rule

Three numbers, each with a 95% range from resampling the 420 ordered list pairs (10,000 resamples, seeded):

1. **round 7 against round 2**, head to head: the five rounds together;
2. **round 7 against round 4**, head to head: the last three rounds;
3. **round 7 less round 2**, game by game, each against the sealed network.

The rule reads four groups of games: round 7 against round 2, round 7 against round 4, and rounds 7 and 2 against
the sealed network. Every game of the final block must have been played before it is read. In order:

- **NO_VERDICT:** more than 1% of the games are void in any of those four groups. This comes before the rest.
- **GO:** the lower end of 1 is above 53%, and the lower end of 2 is above 51%, and the range of 3 is wholly
  above zero.
- **NO_GO:** the upper end of 1 is below 53%.
- **UNCLEAR:** anything else.

**Why 53%.** Round two added 1.2 points head to head for two hours of labels. Five rounds at that rate would stand
near 56%; five rounds at half of it, 53%. Below half that rate a point costs more than three hours of labels, and a
loop of this recipe is too slow on this machine to be worth building. That sum is rough: points against different
opponents do not add, and about half of round two's 1.2 points was matched by a control given more old labels.

**Why 51% for the last three rounds.** A gain that all came in the first rounds is not a loop. Three rounds that
still add must together show clearly more than a point, about what round two alone added. Number 3 guards against a
gain over an ancestor that does not show against the original network, which may be a habit of playing one's own
line.

## What a verdict would mean

- **GO** says rounds of this recipe keep adding at this size, and a longer loop is worth its cost. It does not say
  how far such a loop goes.
- **NO_GO** says five more rounds added less than three points over round two, and this recipe does not carry a
  loop. It does not say that no recipe does: labels kept from earlier rounds, a larger search and a wider network
  are untried.
- Either way the report shows each round's step, the curve against the sealed network, each number by network and
  by block, and each label layer's totals, among them how often the search beats the network it uses.

## Known limits, before the games

- One chain of trainings a network. The three networks are three chains, and the ranges resample list pairs: they do
  not carry the luck of training. In the second round two training runs differed by 0.1 points.
- Each network trains only on its latest two layers. Whether keeping earlier rounds' labels would do better is not
  tested here.
- Points against different opponents do not add. Number 1 is a single head-to-head figure for that reason.
- The value head is held to the network's own value in every round, so the search's cut-off estimate comes from a
  head no round has trained toward anything new. Each round holds it to the round before, not to the original, so
  whatever it drifts by adds up along the chain.

## Seeds

| Use | Seeds |
| --- | --- |
| Labels, round R (3 to 7), the search plays | 95000000 + 10000 R to + 419 |
| Labels, round R, the search watches | 95005000 + 10000 R to + 419 |
| The final block | 95500000, 95510000, … 95570000, 420 each |
| The search's own seeds in a label game | 20000000 + 1000000 × layer onward, layers 30 to 75 (layer = 10 R, or 10 R + 5 where it watches) |
| The tool's own test, on 6 list pairs | 95900000 to 95999999 |

No file in the repository used a seed in 95000000 to 95999999 before this attempt.

## Run

```
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill3.py loop      # five rounds, about eleven hours
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill3.py final     # once
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill3.py verdict
```

The first label game refuses to start unless this file and the tools (`RULE_FILES` in `distill3.py`) are committed,
and writes down their hashes. After that this file cannot change. A tool can be repaired by a commit; the final
block's record names any that was. The final block writes the hashes down again when it starts and refuses to be
read if any has changed since. A run is stopped by stopping its whole process tree, never the parent alone.
