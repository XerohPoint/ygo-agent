# Edison search distillation pilot

**Result, December 2, 2026: NO_GO by the rule below.** Trained on what search chose, the three networks scored 53.1%
against the networks they started from (95% range 51.5 to 54.6), under the 55% this pilot asked for. The gain is
real and small: [the result](#the-result-no_go-december-2-2026) is at the end.

Started December 1, 2026. Everything from here to the result is as committed at `7e9d9ae`, before any evaluation
game: the question, the method and the rule. An independent review of the tool on December 1, while the labels were
still being played, changed the rule and the method in the ways marked *review* below; no evaluation game on the
development or final seeds had been played.

## The question

[M2's search](edison-search.md) beats the network it searches with by 30 points, but it costs about a minute of CPU a
game and the network itself learns nothing from it. Systems that reached top human level trained the network on what
search found, searched again with the better network, and repeated. Whether that loop can run on this machine depends
on one thing first: **if a network is trained on what search chose, does it play better without search than the
network it started from?**

If it clearly does, the loop is worth building. If it does not, a stronger engine has to come from somewhere else.

## Method

1. **Labels.** Search games at M2's frozen setting (64 rollouts, depth 48, 4 candidates, margin 1.0) on the 21 training
   lists, with the three sealed Stage B networks and the r5 search binary, both unchanged. A layer is every ordered
   pair of different lists with the search in each seat: 840 games. The searching network rotates by pair; its
   opponent plays without search and is the same network in three layers of nine and each of the other two in three.
   Ten layers, 8,400 games. Layers 0 to 8 train; layer 9 is held out.
2. **Rows.** Each game is replayed through the certified module on its recorded moves, and every decision the search
   considered is stored as the searching network read it, with the option search played. A replay must reproduce
   every observation byte, seat, option count, the winner and the length, or the game is dropped and counted. A
   layer with more than 1% of its games void or dropped is refused.
3. **Training.** Each network is fine-tuned from its sealed checkpoint on its own rows: cross-entropy on the option
   search played, plus 0.25 times the squared error of the value head against the value the original network gave.
   Adam, learning rate 3e-4, gradients clipped to norm 0.5, batches of 256, 8 epochs. The epoch kept is the one that
   agrees most with the target on the held-out layer, the earliest on a tie. The value term is there so that this pilot changes the policy
   and leaves the value's meaning alone. Before the first update the original network must reproduce, from the stored
   rows of both the training and the held-out layers, the value it recorded (mean squared error at most 1e-6) and
   the choice it recorded: in at least 97% of the rows where search departed from it and 90% of the rest, where the
   rule against repeating a move sometimes made it play its second choice.
4. **Control.** The same training, on the same rows, with the target replaced by the option the network itself would
   have played. It shows what this much fine-tuning does when the target holds nothing from search. *Review:* it
   keeps the epoch its network's search arm kept, so that the two arms differ in the target alone.

Search left the network's choice on about one searched decision in six in M2, so most rows teach a network its own
choice. The signal is in the rest.

## Evaluation and the rule

On seeds no step has read, with the native binary, at the frozen search setting where a side searches:

- **Head to head, no search.** Each trained network against the network it started from, on every ordered pair of
  different training lists, in both seats: 2,520 games for the search arm and 2,520 for the control.
- **Against the other networks, no search.** *Review.* Each search-trained network against each of the other two
  sealed networks, and the network it started from in its place in the same games on the same seeds: 5,040 games
  each. The gain is the trained network's score less its parent's, game by game. Two sealed networks meeting is the
  same game whichever is called the parent, so the parents' 5,040 are 2,520 games each scored for both sides: their
  score over the three networks is a half by construction, and the gain over the three is the trained networks'
  score less a half.
- **With search,** 336 games each on the 168 neighbouring pairs, the search in each seat: the original searching
  against itself; the trained network searching against the original; the trained network searching against itself;
  the original searching against the trained network.

Scores are the share of games won, a draw counting half. Ranges are 95%, from 10,000 resamples of the list pairs.

**GO** if all four hold for the search arm, without search:

1. head to head, the lower end of the range of its score over the three networks is above 55%;
2. head to head, each of the three networks scores above 50%;
3. head to head, the control's whole range lies below the search arm's range;
4. against the other two sealed networks, the whole range of its gain over its parent is above zero.

**NO_GO** if the upper end of the search arm's head-to-head range is below 55%. **UNCLEAR** otherwise.
**INCOMPLETE**, with no verdict, if more than 1% of the games are void in any of the four groups the rule reads.
A game void because its worker was killed by signal 9 is played again on its own seed, once, and listed: that is
the owner stopping a run to use the machine, or the binary's one-hour limit on a game when the machine is loaded. A
game is a function of its job, so playing it again chooses nothing. Void a second time, or for any other reason, it
stands. The same holds for label games.

*Why line 4.* Every label is search's answer to the parent network: the rollouts play the parent in both seats, and
in a third of the layers the opponent is the parent too. A network trained on them could beat its parent by learning
what that one network does wrong and be no stronger against anything else. Line 4 asks for a gain against two
networks its labels were not answers to. It has no size bar, because no number for it was chosen before the review;
its size is reported.

Why 55%: search itself scores 80% against the network. A network that reaches 55% has taken in a sixth of that edge
from one pass over about nine hours of labels, which is enough per round to make repeating it worthwhile. Below that,
one round at this size does not move the network enough to carry a loop.

A line can fail while the verdict is not NO_GO: head to head above the bar with line 4 failing is UNCLEAR, and is
reported as a network that learned its parent.

The games with search are reported and are not part of the rule. They show whether search still adds to the trained
network, and whether the trained network with search is stronger than the original with search, measured as the
difference between their scores against the original without search on the same seeds. This binary searches for one
seat only, so the two are not played against each other.

**Development and the final block.** The settings above are the first attempt. A development block of evaluation
seeds may be played while the method is being made to work, and any change made after seeing it is recorded here.
The final block is played once, on the method as committed, and gives the verdict. The tool refuses to play or
analyse it unless this file, both scripts and the three search scripts that play, score and export are committed
and unchanged since its first game, and the report counts how many times each group was started. Nothing in the tool could stop a second final block played in another
directory; that there is one is an undertaking.

**What every game shares.** The search binary, card scripts, card database, lists, code list and the three sealed
networks are hashed at the first label game. Label games, the collection of rows and the evaluation check them;
collection and analysis check each game against the job that should have produced it; and the evaluation checks
each training run against the sealed network, rows and settings it should have used.

## Seeds

| Use | Seeds |
| --- | --- |
| Labels, layer L | 93000000 + 1000 L to 93000419 + 1000 L |
| Evaluation, development | 93200000 to 93200419 without search, 93201000 to 93201167 with |
| Evaluation, final | 93500000 to 93500419 without search, 93501000 to 93501167 with |
| Smoke runs | 93900000 and 93910000 onward |

The games against the other networks use the head-to-head seeds of their block, so that all four groups without
search meet on the same deals. No file in the repository used a seed in 93000000 to 93999999 before this pilot.

The search's own random stream is seeded apart from the deal. The evaluation's streams start at 7000000, which is
also where label layer 6's start. The deals differ, so no game is repeated.

## Cost

A search game takes about a minute of CPU, so the labels take about eleven hours on 15 workers. Rows take minutes.
Training is six short runs on the GPU. An evaluation block is about an hour and three quarters: 15,120 games
without search in about ten minutes, and 1,344 with search.

## What a GO would not show

- That the network is stronger against everything. The head-to-head favours it by construction, as line 4 explains,
  and line 4 covers two networks trained the same way on the same lists. Two thirds of the training rows also come
  from games against exactly those two, though the labels in them answer the parent. A different kind of opponent
  is untested.
- That the gain compounds. One round is one step; whether a second round, searching with the trained network, adds
  as much again is the next experiment.
- Anything about people. Every opponent here is one of these networks, and some of search's edge comes from
  punishing mistakes a person would not make.
- Anything about hidden information. The search still knows the opposing list and deals hidden cards uniformly, and
  a network trained on its choices inherits that.
- A better value head. It is held where it was.
- Anything beyond the 21 training lists and the 225 cards the networks know.

## Reproduce

```
P="python tools/edison/distill/distill.py"
for layer in 0 1 2 3 4 5 6 7 8 9; do $P labels --layer $layer --workers 15; $P collect --layer $layer --workers 15; done
$P train                              # runs distill_train.py with the GPU environment's Python
$P direction                          # a barely trained network must score below a quarter, in each seat
$P play --block dev --workers 15      # development
$P analyze --block dev
$P play --block final --workers 15    # once, after this file and the tool are committed
$P analyze --block final
```

`--smoke` on `labels`, `collect` and `train`, and `--block smoke`, run a few games of every step under `smoke/`.
`labels --replay-killed` and `play --replay-killed` play again, once, the games a killed worker left void.

Output is in `/home/mada/ygo-agent/build/edison-distill-2026-12-01/`.

## The result: NO_GO, December 2, 2026

Played on the method as committed, with no change after the development block. Every opponent here is one of these
networks; none of this is strength against people.

**Labels.** 8,400 search games, none void. Search won 6,622 (78.8%) and left the network's choice on 89,434 of
563,871 searched decisions (15.9%). All 8,400 replayed byte for byte into rows, none dropped. Layers took about an
hour each, 9 hours 53 minutes in all.

**Training.** About 170,000 rows a network, 25 minutes for the six runs. Kept epochs: 6, 3 and 7. The direction
check passed.

**The final block.** 16,464 games, none void, each group started once.

| Without search | Score | 95% range |
| --- | ---: | --- |
| Search arm against its parent, three networks | 53.1% | 51.5 to 54.6 |
| by network: 1702, 1703, 1704 | 54.6%, 53.5%, 51.2% | |
| Control against its parent | 50.7% | 49.3 to 52.1 |
| Search arm against the other two sealed networks | 53.7% | 52.5 to 54.9 |
| its gain there over its parent | +3.7 points | +2.5 to +4.9 |

| Rule line | Holds |
| --- | --- |
| 1. Lower end above 55% | No: 51.5% |
| 2. Each network above 50% | Yes |
| 3. Control's range wholly below the search arm's | No: they overlap between 51.5% and 52.1% |
| 4. Gain against the other networks wholly above zero | Yes |

The upper end of the search arm's range, 54.6%, is below 55%: **NO_GO**.

A recount from the game files alone, using no function of the tool, gives the same three scores and ranges that
differ only in the fourth decimal place, from the resampling.

**The development block,** played first as a full-size rehearsal and read only for faults before the final block
began, says the same: 53.6% (52.0 to 55.2) against the parent, control 50.0% (48.7 to 51.3), gain against the other
networks +2.6 points (+1.5 to +3.7).

**With search,** 336 games a row, scored for the searching seat:

| Searching | Against, without search | Final | Development |
| --- | --- | ---: | ---: |
| Sealed | Sealed | 82.7% | 81.6% |
| Search-trained | Sealed | 85.4% | 80.1% |
| Search-trained | Search-trained | 81.9% | 79.2% |
| Sealed | Search-trained | 79.5% | 78.9% |

The trained network with search, less the sealed network with search, against the sealed network: +2.7 points
(−2.4 to +8.0) on the final block and −1.5 (−6.6 to +3.6) on the development block. Nothing is shown either way.
Search adds as much to the trained network as to the sealed one.

### What it shows

- **Something of search does pass into the network.** Two blocks agree on about 53.5% against the parent. The gain
  holds against two networks the labels were not answers to, and it is about as large there, so it is not the
  network learning its parent. The control, trained the same way on its own choices, stays at 50%.
- **It is a tenth of what search gives.** Search adds about 32 points over the bare network; one round of this
  recipe keeps about 3. At ten hours of labels a round, that does not carry a loop, which is what the bar asked.
- **This is a verdict on this recipe at this size.** It does not show that training on search cannot work here.

### Why so little, from the held-out layer

`distill_diag.py` compares the sealed network and both arms on layer 9, which no training read. The three networks
agree closely; the figures are their ranges.

| On the held-out layer | Control | Search arm |
| --- | ---: | ---: |
| Leaves the sealed network's choice, where search stayed | 4.9% to 5.1% | 9.8% to 10.2% |
| Leaves it, where search departed | 4.0% to 4.2% | 12.4% to 13.6% |
| Plays search's option, where search departed | 2.2% to 2.5% | 7.4% to 7.9% |

- **The network has not learned when to depart.** It changes its choice almost as often where search stayed as where
  search departed, and reaches search's option in about one departure in thirteen. Its agreement with search on the
  held-out layer fell, from 83% to 77%, at every epoch.
- **Most departures are close to noise.** Search's estimated gain where it departed has a median of 0.09 against a
  mean error of 0.07, and only a quarter of the departures (24% to 26%) have a gain above twice their own error. At
  64 rollouts search wins by many small edges, a few large ones and some mistakes, and a single hard label cannot
  tell the network which is which.
- **The fine-tuning step is coarse.** The control changed 5% of the sealed network's choices on the held-out layer,
  and 3% on the rows it trained on, while being trained on those very choices. That cost nothing in play, but a
  step that large blurs a signal this small.
- **The value head was held still.** Systems that made this loop work also taught the value from the games' results.

### What a second attempt would change

Not started; whether to try is the owner's decision. It would be a new pilot with its own final seeds.

1. **Cleaner labels:** train toward search's option only where its gain is clear of its error, and toward the
   network's own choice elsewhere; or spend more rollouts on the decisions where search wants to depart.
2. **A target that carries size:** a distribution over the candidates from their estimated values, in place of one
   option. The binary records the first and the best candidate's value today, so this needs a small change to it.
3. **A finer step:** a lower learning rate, chosen so that the control leaves the sealed network's choices alone.
4. **The value head:** trained on the results of the search games.

Each round costs about what this one did: ten hours of labels and under four hours for the rest.

### Reproduce and files

The commands under [Reproduce](#reproduce), at `7e9d9ae`. Reports are in
`tests/edison/reports/distill-2026-12-01/`: `evaluation-final.json` and `evaluation-dev.json`. The games, rows and
trained networks are in the output directory above and are not committed.
