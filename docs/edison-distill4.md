# Edison search distillation: what to change before a longer loop

**Status: development. Design and reading written on December 7, 2026, before any of its games without search.**
Nothing here gives a verdict. A longer loop would need its own rule and a final block.

The [loop pilot](edison-distill3.md) ended GO, with the step a round adds shrinking toward its end: 1.3 points head
to head in rounds 3 to 5, 0.7 in round 7. Before days of machine time go into a longer loop, this asks whether a
round's training can be changed, at no cost in labels, so that the step is larger.

All strength here is against these networks, which are weak pilots. Nothing here is a statement about human play.

## What is run

One more round of labels on the round-7 networks, as the pilot would have taken it: two layers of 840 games, the
search playing one seat in the first and watching in the second. Each round-7 network is then trained on its rows in
four ways, one training run each:

| Set | Rows trained on | Value head |
| --- | --- | --- |
| `same` | the new two layers | held to the network's own value: the pilot's recipe, by the pilot's trainer |
| `kept-all` | the new two layers and those of rounds 3 to 7 (twelve layers) | as `same` |
| `kept-two` | the new two layers and those of rounds 6 and 7 (six layers) | as `same` |
| `value` | the new two layers | trained toward the search's estimate of the network's own choice |

Everything else is the pilot's: lead target, beta 30, learning rate 3e-4, four epochs.

- **Kept rows.** An earlier round's rows were searched for an ancestor. Their target is built as for the network's
  own rows: its present distribution, with each compared option's log weight raised by the lead the ancestor's search
  found. On those rows the value head is held to the present network's own value. Four epochs over more rows is more
  updates: three times as many for `kept-two`, six times for `kept-all`.
- **Value.** No round has trained the value head; each held it to the round before. The search uses it where a
  rollout is cut off at depth 48. On round 7's layer where the network plays both seats (49,884 decisions with a
  search estimate, everything on a scale from −1 to 1), the value head agrees with the game's outcome less well than
  the search's own estimate does (correlation 0.48 against 0.60), and it runs high: its mean is +0.18 where the
  search's estimate and the outcomes both average +0.08, and where the search reads a position as even it reads
  +0.19. The search's estimate of the network's own choice is the mean of the 24 to 32 rollouts the search gives
  that option whatever it finds, so it carries no selection, and it is on the value head's scale. The `value` set
  trains the head toward it, with the weight the loss already gives the value term. At about one decision in nine
  the search compared nothing and recorded no estimate; there the head is held as before.

The new trainer (`distill4_train.py`) with neither change is the pilot's training: run on round 7's rows from the
round-6 network it gave back the pilot's round-7 network for optimizer 1702, parameter for parameter (the same
sha256, `1c275598729c1652…`) and the same loss in every epoch.

## Games, and how they are read

Without search, by the pinned binary, on twelve new blocks of 420 seeds (96200000, 96210000, … 96310000): every
ordered pair of the training lists, both seats, three networks, 30,240 games a group. Each of the four sets plays
round 7 and the sealed network; each of the three changed sets plays `same`.

For each changed set, two numbers, each with a 95% range from resampling the 420 ordered list pairs:

1. the set against `same`, head to head;
2. the set's score less `same`'s, game by game, both against round 7.

- **Better than the pilot's recipe:** the range of 1 is wholly above 50% and the range of 2 wholly above zero.
- **Worse:** both wholly on the losing side.
- **No clear difference:** anything else.

Each set's score against the sealed network, and each number by network and by block, are shown beside them.

**The `value` set is read differently.** Play without search uses the value head for nothing, so these games show
only whether training the head helps or harms the choices that share the network with it. What the change is for, a
better search and so better labels, is not measured by them. Beside the games the table shows how well the value
head fits the search's estimates on round 7's two layers, which the `value` set does not train on, before and after
its training. The fit counts as **better** if, in all three networks and on both layers, the mean squared distance
from the search's estimate falls and the gap between the head and the search shrinks as stated below. If `value` is
not worse in play and the fit is better, the next step would be to measure the search with the new head; that is not
done here.

*The gap, restated on December 7 after the tool's own test and before any training on the real labels.* The test
printed the fit before training on round 7's real rows, and it differs by layer. Where the network plays both seats
(layer 75) the head stands 0.06, 0.08 and 0.16 above the search in the three networks, which is the gap the
diagnostic above found. Where the search plays one seat (layer 70) it is already within 0.04 of level, on either
side. "At least halved" was written for the first case and means little in the second. So: a gap of 0.05 or more
before training, either way, must at least halve in size; a gap smaller than 0.05 must stay smaller than 0.05. No
figure from after a real training had been seen when this was written; the test's own trainings ran two or three
updates on a few hundred rows.

## Known limits, before the games

- One training run a set. In the second round two runs of one training differed by 0.1 points.
- The kept sets do more updates and see old labels: the two are not told apart. For a loop the bundle is what
  counts, since neither costs a label game.
- The kept rows were trained on once already, by the ancestor they were searched for. That training moved the
  network toward those leads, and the target here raises its present distribution by the same leads again: on old
  rows the push is repeated, not only continued. A kept set's result is more rows, more updates and a stronger
  target on old rows together.
- The two terms of the loss share one limit on the size of a step, and in the pilot's training that limit is at work
  in more than four steps in five (measured on round 7's training: the gradient is three to four times the limit).
  Training the value head adds to the gradient, so in the `value` set each step moves the choices less. If `value`
  is no better or worse in play, that may be why. The trainer reports the gradient's size.
- Three sets are each compared with `same`, with no allowance for making three comparisons.
- A set chosen on these blocks is flattered on them.
- This is one round, from round 7. A change that helps here might not keep helping over many rounds.

## Seeds

| Use | Seeds |
| --- | --- |
| Labels on the round-7 networks, the search plays | 96080000 to 96080419 |
| Labels, the search watches | 96085000 to 96085419 |
| Games | 96200000, 96210000, … 96310000, 420 each |
| The tool's own test | 96900000 to 96999999 |

No file in the repository used a seed in 96000000 to 96999999 before this.

## Run

```
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill4.py labels --line 0   # then rows; then line 1
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill4.py train
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill4.py play
```

*Result: not yet played.*
