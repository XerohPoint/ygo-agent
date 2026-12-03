# Edison search distillation, second attempt

**Status: development finished without a candidate worth a final block. The first attempt's NO_GO stands.**
A second round of labels, taken from the improved network, was then tested as development. By the rule written
before its games it **adds**, by a small margin: +1.9 points against the starting network and 51.2% against round one.
See [A second round](#a-second-round).

The first attempt ([edison-distill.md](edison-distill.md)) trained each network on the option search played and
gained 3.1 points against the network it started from, where its rule asked for 5. It closed with four things a second
attempt would change. This is that attempt. It tested each of them, and none moved the result:

| Changed | Result |
| --- | --- |
| Cleaner labels: train toward search only where its gain is clear of its error | no better |
| A target that carries size: every compared option's estimate, as a distribution | the same as the first attempt |
| A finer step | worse |
| More labels | a little better in play: about a point for two more layers ([the second round's control](#result-a-second-round-adds-by-the-rule-and-the-gain-is-small)) |
| A deeper network, longer training | no better |

All strength figures here are against these networks, which are weak pilots. None is a statement about human play.

## Two things the first write-up got wrong

The first attempt's doc is frozen with its rule, so the corrections are made here.

- **"Most departures are close to noise" was too strong.** 60 games were searched twice with two search seeds
  (4,267 decisions of the searching seat, in games that follow the network). Where the first search departed, the
  second departed too in 47.5% and to the same option in 36.1%. Scored on the second search's deals, a departure of
  the first is worth 0.107 in win probability, 55% of the 0.195 the first search itself recorded. By how far the
  recorded gain stood above its error: 1 to 1.5 errors, true gain 0.020; 1.5 to 2, 0.048; 2 to 3, 0.123; above 3,
  0.434. So the labels carry real signal, most of it in the clear departures, and the estimates of an option's lead
  agree between the two searches (correlation 0.84 at 24 deals, 0.57 at 8).
- **"The fine-tuning step is coarse" pointed the wrong way.** Lower learning rates did worse in play (below).

## The first attempt's labels, other targets

Six variants trained on the first attempt's rows, layers 0 to 8, and played on its development block (2,520 games
against the parent, 5,040 against the other two sealed networks, no search). Ranges are 95%.

| Variant | Against its parent | Against the other two |
| --- | ---: | ---: |
| First attempt, for reference | 53.6% (52.0 to 55.2) | 52.6% |
| Hard labels, learning rate 3e-5 | 49.9% (48.3 to 51.5) | 50.4% |
| Network's own distribution where search stayed, shifted where it departed, 1e-4 | 51.8% (50.4 to 53.2) | 50.9% |
| The same, shifted only at departures above twice their error | 51.6% (50.2 to 53.0) | 50.9% |
| The same as the second row at 3e-5 | 50.2% (48.6 to 51.8) | 50.7% |
| Hard labels, departures weighted 5 times, 12 epochs | 49.4% (47.7 to 51.1) | 50.4% |
| Hard labels at clear departures only, weighted 10 times, 12 epochs | 50.4% (48.7 to 52.0) | 52.1% |

None beats the first attempt. The first attempt's rows hold one fact about a decision, the option search played, and
that is all these targets could rearrange.

## New labels: every option the search compared

The search binary now also records, for every option it compared at a decision, that option's **lead**: the mean
difference between its rollout result and the network's own choice's on the deals both finished, with its standard
error and the number of deals (`pimc.h`, `edison_search.cpp`, the game's `candidates`). It is reporting only. The
binary built with it played 16 games identical to the pinned binary's in status, winner, checksum, moves, search log
and rollout count, and an independent review of the change found that it touches no decision and no random draw.
Its sha256 begins `eefde9516151447b`; the pinned binary's, which plays every evaluation game, `1ab4aac929da2269`.

Ten layers of 840 games were played at the first attempt's setting (64 rollouts, depth 48, 4 candidates, margin 1):

| Layers | Who plays | Games | Void | Searching seat won | Searched decisions | Search departed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 0 to 4 | search, in one seat | 4,200 | 0 | 78.4% | 279,347 | 15.8% |
| 5 to 9 | the network; search watches one seat | 4,200 | 0 | 51.2% | 286,488 | 20.5% |

Layers 5 to 9 are new in kind: their positions are the ones a network without search reaches, which is where a
trained network will be playing. 565,835 rows, none dropped, 9 hours 59 minutes on 15 workers.

**The lead target.** At a decision the target is the network's own distribution with each compared option's log
weight raised by beta times its lead, the lead first shrunk toward zero by its uncertainty: spread² / (spread² +
error²), with spread 0.16, how much true leads vary on the twice-searched positions. Options the search did not
compare keep the network's weight. The value head is held to the network's own value, as before.

## An offline score, and how far to trust it

A network that was not trained on a set of rows can be scored on it without playing: the mean, over decisions, of the
lead of the option it would play, the parent's choice counting zero. It turned out to be an index, not a measure:

- **It runs low.** After its first round (8 deals to each of four options, 10 to each of three) the search gives its
  last 16 deals to the network's choice and the one other option that led. A lucky start is diluted and an unlucky one
  kept whole, so a recorded lead is low on average. On the twice-searched positions, an option that survived the first
  round in one search stood 0.035 above the other search's estimate of it (four options compared) or 0.026 (three); one
  that did not, 0.017 or 0.019 below. That fits a shortfall of 0.014 and 0.013 for an option taken at random, and none
  where two options were compared.
- **Adding the shortfall back over-corrects.** An option that nearly always leads has almost no shortfall, and a
  trained network favours such options. The true figure lies between the recorded mean and the corrected one.
- **An option the search did not compare counts zero**, which flatters a network that moves to one.
- **Its error treats decisions as independent**, which they are not within a game.

Scored on all ten new layers, which no network trained on the first attempt's rows had read, the recorded mean on the
network-line layers ranks those networks as play did:

| Network (old labels) | Development block, against its parent | Recorded mean lead, layers 5 to 9 | Layers 0 to 4 |
| --- | ---: | ---: | ---: |
| First attempt | 53.6% | +0.00035 | −0.00216 |
| Own distribution, shifted, 1e-4 | 51.8% | +0.00020 | −0.00174 |
| Shifted at clear departures only | 51.6% | +0.00009 | −0.00108 |
| Clear only, weight 10, 12 epochs | 50.4% | +0.00007 | −0.00455 |
| First attempt's control | 50.0% | −0.00016 | −0.00122 |
| Own distribution, shifted, 3e-5 | 50.2% | −0.00020 | −0.00208 |
| All departures weight 5, 12 epochs | 49.4% | −0.00042 | −0.00653 |
| Hard labels, 3e-5 | 49.9% | −0.00043 | −0.00268 |

(Errors about 0.0001.) So it is used below to compare trainings cheaply, on the network-line layer, and every
conclusion that matters was then checked in play. An earlier reading of mine, that the first attempt's networks took
in "9% of search's gain" by this score, should not be relied on: search's own figure is bent by the same shortfall.

On the search-line layers every trained network scores below zero, and lower the more choices it changes. The
shortfall explains part of that, not all. It is not understood.

## The new rows in play

Trained on layers 0 to 3 and 5 to 8, with layers 4 and 9 held out; played on the development block.

| Variant | Against its parent | By network | Against the other two |
| --- | ---: | --- | ---: |
| First attempt, for reference (old labels) | 53.6% (52.0 to 55.2) | 56.3, 52.0, 52.5 | 52.6% |
| Lead target, beta 30, learning rate 3e-4 | 53.6% (52.1 to 55.1) | 55.2, 52.6, 52.9 | 52.6% (51.5 to 53.7) |
| The first attempt's hard labels, on the new rows | 52.4% (50.8 to 54.0) | 53.5, 52.5, 51.1 | 52.0% (50.7 to 53.3) |
| Lead target, on two layers only (0 and 5) | 52.3% (50.9 to 53.8) | 51.9, 52.7, 52.4 | 51.9% (50.9 to 53.0) |

The lead target on new labels reproduces the first attempt almost to the decimal, with different networks, different
labels and a different target. The hard-label run is the first attempt's method repeated on independent labels, and
lands within its range. A quarter of the labels gives 2.3 points where all of them give 3.6; the ranges overlap, so
the games neither confirm nor rule out the offline reading below that more labels add little. *(The two-layer row
was played after the second round's design was committed; that design's sentence "two layers of labels do about as
well as eight" rested on the offline score alone.)*

## Why it does not move: one network, held-out layers

Network 1702, lead target, scored on held-out layer 9 (network line). "Plays the target's option" is over the fifth of
decisions where the target's top option is not the network's own.

| Training | Recorded mean lead | With the shortfall added | Plays the target's option, held out | On its training rows |
| --- | ---: | ---: | ---: | ---: |
| Before training | 0.0000 | 0.0000 | 8% | 8% |
| Beta 10, learning rate 1e-4, 4 epochs | +0.0006 | not measured | not measured | not measured |
| Beta 30, 1e-4 | +0.0009 | not measured | not measured | not measured |
| Beta 100, 1e-4 | +0.0010 | not measured | not measured | not measured |
| Beta 30, 3e-4, two layers of labels | +0.0005 | +0.0010 | 15% | 19% |
| Beta 30, 3e-4, eight layers | +0.0007 | +0.0013 | 16% | 18% |
| The same, the network four layers deeper | +0.0008 | +0.0014 | 16% | 18% |
| Beta 30, 1e-3, 12 epochs | +0.0010 | +0.0019 | 20% | 25% |
| Beta 30, 3e-4, search-line layers only (0 to 3) | +0.0005 | +0.0010 | 15% | 17% |
| Beta 30, 3e-4, network-line layers only (5 to 8) | +0.0006 | +0.0012 | 16% | 18% |

(Errors on the leads about 0.0003 to 0.0004.)

- **More labels do not help on this score.** Four times the data moves nothing beyond its error. *(In play they are
  worth a little: the second round's control, played later, gained about a point from two more layers.)*
- **A deeper network does not help.** Four more attention layers, each starting as the identity, give the same figures.
- **Longer and harder training overfits.** Over 12 epochs the gain on the training rows more than doubles while the
  held-out gain stays flat.
- **The kind of game the labels come from does not matter.**
- **The network learns a little about where the search's option is better, and not when.** After training it plays
  the target's option at about one in six of the decisions where the target differs, on rows it has never seen, and
  barely more on the rows it trained on. The limit is not memory of the labels. It is that what tells a good
  departure from a bad one is the outcome of looking ahead, and the network, as it reads a position, cannot
  reproduce that.

## No final block

The rule for a verdict is the first attempt's: the lower end of the head-to-head range above 55%. The best variant
here scores 53.6% on the development block with an upper end of 55.1%, on a block the same size as a final one. No
candidate could meet the rule, so no final block was played. The first attempt's NO_GO stands as the verdict on one
round of distillation at this size, now with three independent measurements of the same small gain (53.1% final and
53.6% development for the first attempt; 53.6% and 52.4% development here). The second attempt's final seeds were
never read.

## A second round

*Written before any of its evaluation games was played.*

The first attempt's bar was set for one round at ten hours of labels. Two findings change what a round costs and what
there is to ask: two layers of labels do about as well as eight, and no change to the training lifts one round's gain.
A loop is many rounds. If a second round of labels, taken from the improved network, adds a gain like the first, cheap
rounds could add up; if it adds nothing, there is no loop to build on this network.

- **Round one** is the lead-target variant above (networks `n20…`).
- **Labels:** two layers of 840 games with the search on the round-one networks: layer 10, the search plays one seat;
  layer 15, the game follows the network while the search watches.
- **Second:** each round-one network trained on its own two layers, with round one's settings.
- **More, the control:** each round-one network trained the same way on layers 4 and 9 of the first labels, which
  round one held out: as much further training, on labels that are not answers to the round-one network. Its value
  head is held to the round-one network's own value, as the second's is.
- **Two training runs of each,** on two orders of the rows, so that the luck of a training run can be told from
  the labels. *Review.*
- **Games,** without search, on four blocks of 420 seeds (the development block and three new ones), every ordered
  pair of lists, both seats, three networks: 10,080 games a group. Each of the four trained sets against the sealed
  network and against round one; round one against the sealed network.

**How it will be read.** Three numbers, both training runs together, each with its range from resampling list pairs:

1. second against round one, head to head;
2. second less round one, game by game, both against the sealed network;
3. second less more, game by game, against the sealed network.

A second round **adds** if the ranges of 1 (above 50%), 2 and 3 (above zero) all lie wholly on the gaining side, and 2
is above zero in each training run taken alone. It **adds nothing** if the range of 2 lies wholly below +2 points.
Anything else is **unclear**. Each number is also shown by network, by block and by training run.

What this cannot settle, known beforehand:

- It is development. The first block is the one the round-one variant was played on before, so round one's score may
  be flattered there, which would push number 2 down on that block. Whatever it shows, a loop would need its own
  pilot with a rule and a final block before anything is claimed for it.
- The ranges resample list pairs. They do not carry the luck of training; the two runs are there to show its size.
- Layers 4 and 9 were looked at while trainings were compared, so round one may agree with them slightly more than
  with fresh labels, which would count against the control.
- The second set differs from the control in several ways at once: fresh labels, positions from round one's own
  games, round one's own best options compared, a stronger network in the rollouts. A gain would not say which
  matters; for a loop the bundle is what counts.

### Result: a second round adds, by the rule, and the gain is small

*Played December 3, 2026. Development only: no verdict.*

**Labels.** No game void, no row dropped.

| Layer | Who plays | Games | Searching seat won | Searched decisions | Search departed |
| --- | --- | ---: | ---: | ---: | ---: |
| 10 | search on a round-one network, against the same network | 840 | 78.3% | 56,468 | 15.3% |
| 15 | the round-one networks; search watches one seat | 840 | 49.5% | 56,478 | 19.8% |

Search on a round-one network beats that network as often as search on a sealed network beat the sealed one (79.4%
over layers 0 to 2, which are laid out the same way), and departs from it barely less often (15.8% and 20.5% in the
first labels). One round has not brought the network measurably nearer to its search.

**Training.** Twelve runs of four epochs, 37,000 to 39,000 rows a network.

**Games.** Nine groups of 10,080, none void. Ranges are 95%, from resampling list pairs.

| Networks | Against the sealed network | Against round one |
| --- | ---: | ---: |
| Round one | 53.5% (52.7 to 54.2) | |
| Second, first training run | 55.3% (54.6 to 56.1) | 51.3% (50.6 to 52.1) |
| Second, second run | 55.4% (54.6 to 56.1) | 51.1% (50.4 to 51.9) |
| More (the control), first run | 54.5% (53.7 to 55.2) | 50.9% (50.2 to 51.6) |
| More, second run | 54.6% (53.9 to 55.4) | 50.5% (49.8 to 51.3) |

The three numbers, both training runs together:

| | All | By network | By block |
| --- | ---: | --- | --- |
| 1. Second against round one | 51.2% (50.6 to 51.8) | 51.3, 51.5, 50.9 | 51.0, 51.4, 50.8, 51.7 |
| 2. Second less round one, against sealed | +1.9 points (1.1 to 2.7) | 1.5, 3.0, 1.2 | 2.1, 2.3, 1.5, 1.7 |
| 3. Second less more, against sealed | +0.8 points (0.05 to 1.55) | 0.1, 1.6, 0.7 | 1.4, 1.1, 0.8, −0.1 |

Number 2 in each training run alone: +1.9 (1.0 to 2.7) and +1.9 (1.1 to 2.8).

**By the rule a second round adds.** All three ranges lie on the gaining side, and number 2 is above zero in each
run. What that is worth:

- **Number 3 passes by a hair.** Its lower end is +0.05 points, and it is about nothing in one network and one block.
  Head to head against round one, second and more are not told apart: +0.5 points (−0.2 to 1.3).
- **The control gains too:** +1.1 points (0.3 to 1.9) against the sealed network, 50.7% (50.1 to 51.3) against round
  one. Further training of the same kind, on first-round labels the network had not trained on, is worth about half of
  what the second round is. So "more labels do not help", read above from the offline score, was too strong. In play,
  against the sealed network: two layers 2.3 points (one block), eight layers 3.5, eight and then two more 4.5.
- **Fresh labels from the improved network are worth more than old ones, by a little:** number 3, +0.8 points.
- **Whether rounds shrink cannot be said.** Two layers of labels from the sealed network were worth 52.3% (50.9 to
  53.8) against it; two layers from round one are worth 51.2% (50.6 to 51.8) against round one. The ranges overlap.
- **Training luck is small.** The two runs differ by 0.1 points (−0.8 to 0.7) for the second and for the control.
- **Round one holds on seeds nothing had read:** 53.8%, 53.5% and 53.0% on the three new blocks, 53.6% on the
  development block. Number 2 is no lower on that block than on the others, so the worry noted above did not show.
- **Two rounds together stand at 55.3% against the sealed network.** That is where the first attempt's bar was, but
  it is not that test: twelve hours of labels in two rounds, development blocks, a variant chosen on one of them.

**What it means for a loop.** Rounds stack, slowly. A round of two hours of labels and a few minutes of training added
1.2 points head to head, and part of that would have come from more of the old labels. Search's margin over the
network it uses did not move. Two rounds do not show whether a third and a fourth keep adding or fade, and that is
what a loop needs. A pilot of a loop would be several cheap rounds under its own rule, written first, with a final
block on seeds nothing has read (this attempt's 94500000 block is unread, but a new attempt should take a new range).
It has not been started; it is the owner's decision.

## Seeds

| Use | Seeds |
| --- | --- |
| Labels, layer L (0 to 9) | 94000000 + 1000 L to 94000419 + 1000 L |
| Second-round labels, layers 10 and 15 | 94010000 to 94010419, 94015000 to 94015419 |
| Second-round games | 93200000 (the first attempt's development block), 94200000, 94210000, 94220000, 420 each |
| Positions searched twice | 94900000 to 94900419, every seventh pair |
| A final block | 94500000 onward: never played |

Variants were played on the first attempt's development block, 93200000 to 93200419. No file in the repository used
a seed in 94000000 to 94999999 before this attempt.

## Reproduce and files

```
# labels and rows, layer by layer (ten hours)
.venv/bin/python tools/edison/distill/distill2_rows.py labels --layer L
.venv/bin/python tools/edison/distill/distill2_rows.py rows --layer L
# the positions searched twice, and scores on them
.venv/bin/python tools/edison/distill/distill2_rows.py twice && .venv/bin/python tools/edison/distill/distill2_rows.py collect
# a variant: train three networks and play the development block
.venv/bin/python tools/edison/distill/distill2.py variant lead-b30 20 --source second --target lead --beta 30 --learning-rate 3e-4 --train 0-3,5-8 --valid 4,9
# the second round
.venv/bin/python tools/edison/distill/distill2_round.py labels --layer 10   # then rows, and layer 15
.venv/bin/python tools/edison/distill/distill2_round.py train && .venv/bin/python tools/edison/distill/distill2_round.py play
.venv/bin/python tools/edison/distill/distill2_round.py table   # the scores again, from the games on disk
```

All with `JAX_PLATFORMS=cpu`; the tools start their own training on the GPU. Label games use the search binary built
from this commit (`tools/edison/forward_model/build.sh edison_search`), kept beside the pinned one as
`build/forward_model/edison_search_cand`; evaluation games use the pinned binary. Reports are in
`tests/edison/reports/distill2-2026-12-02/`: `variants.jsonl` (every variant played), `layers.json` (totals of each
label layer and the second round's trainings), `round2-scores.json` and `round2-table.txt` (the second round).
Games, rows and networks are in `/home/mada/ygo-agent/build/edison-distill2-2026-12-02/` and are not committed.
