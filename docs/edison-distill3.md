# Edison search distillation, third attempt: the loop pilot

**Verdict, December 3, 2026: GO, by [the rule](edison-distill3-rule.md) committed before any game.** Five more
rounds of labels and training kept adding. Round 7 beats round 2 head to head 54.8% (54.2 to 55.4), beats round 4
52.2% (51.6 to 52.8), and stands 4.4 points (3.6 to 5.1) above round 2 against the original networks. Seven rounds
together stand at 59.7% against the networks they started from, without search.

The step a round adds grew smaller toward the end, and the search still beats the network it uses as often as
before. Both are below.

All strength here is against these networks, which are weak pilots. Nothing here is a statement about human play.

## What was run

As the rule says, with nothing changed and nothing chosen on the way. Rounds 3 to 7 each took two layers of 840
label games with the search on the networks of the round before, and one training of each network on its own rows.
No game without search was played until every round was trained.

- **Labels:** 8,400 games, none void, none replayed after a killed worker; 570,126 rows, none dropped.
- **Trainings:** 15, each four epochs on 36,000 to 40,000 rows. No step failed or was run twice.
- **Time:** 10 hours 58 minutes for the five rounds on 15 workers, about 2 hours 12 minutes a round.
- **Final block:** 15 groups of 20,160 games, 302,400 in all, none void, each group played in one attempt, by the
  pinned binary. The rule's file and the tools were unchanged from the commit the pilot began on (`b43afe7`).

## The rule's three numbers

Ranges are 95%, from resampling the 420 ordered list pairs.

| | Result | Needed for GO | By network | By block |
| --- | ---: | --- | --- | --- |
| 1. Round 7 against round 2 | 54.8% (54.2 to 55.4) | lower end above 53% | 55.5, 54.8, 54.2 | 54.3, 54.8, 56.0, 53.4, 54.4, 56.1, 54.8, 54.8 |
| 2. Round 7 against round 4 | 52.2% (51.6 to 52.8) | lower end above 51% | 52.6, 52.2, 51.8 | 51.6, 53.3, 52.7, 51.9, 51.5, 52.8, 51.8, 52.0 |
| 3. Round 7 less round 2, against sealed | +4.4 points (3.6 to 5.1) | wholly above zero | 3.9, 4.6, 4.6 | 4.5, 4.7, 4.4, 3.9, 5.2, 2.5, 6.4, 3.3 |

All three hold, and each point figure clears its bar in every network and every block. **GO.**

## Round by round

Every figure is from the final block, so rounds 1 and 2 are measured again here on seeds nothing had read.

| Round | Against the sealed network | Added to the round before, against sealed | Against the round before, head to head |
| --- | ---: | ---: | ---: |
| 1 (ten hours of labels) | 53.4% (52.8 to 54.0) | +3.4 | |
| 2 | 55.4% (54.8 to 56.0) | +2.0 | 51.9% (51.3 to 52.4) |
| 3 | 56.5% (55.9 to 57.1) | +1.1 | 51.3% (50.8 to 51.8) |
| 4 | 57.9% (57.3 to 58.5) | +1.4 | 51.3% (50.8 to 51.9) |
| 5 | 58.7% (58.1 to 59.4) | +0.8 | 51.3% (50.7 to 51.8) |
| 6 | 59.3% (58.6 to 59.9) | +0.6 | 51.0% (50.5 to 51.4) |
| 7 | 59.7% (59.1 to 60.4) | +0.5 | 50.7% (50.2 to 51.2) |

- **Every round added.** Each head-to-head range lies above 50%.
- **The step shrinks.** Rounds 3 to 5 each beat the round before by 1.3 points; round 6 by 1.0 and round 7 by 0.7.
  Against the sealed network the last three rounds added 0.8, 0.6 and 0.5. Two rounds do not settle whether that is a
  trend, but nothing here says a longer loop of this recipe would keep the pilot's average of 0.9 points a round
  against the sealed network.
- **The pilot's rate:** rounds 3 to 7 added 4.4 points against the sealed network for eleven hours, two and a half
  hours a point, and the last round nearer five.
- **Rounds 1 and 2 reproduce.** 53.4% and 55.4% here; 53.5% and 55.3% on the second attempt's blocks.

## The search against the network it uses

From the label games: how often the search, playing one seat, beat the same network without it, and how often it
chose another option than the network's.

| Network searched | Search won | Search departed, where it played | Where it watched |
| --- | ---: | ---: | ---: |
| Sealed (layers of the same layout) | 79.4% | 15.8% | 20.5% |
| Round 1 | 78.3% | 15.3% | 19.8% |
| Round 2 | 78.6% | 15.2% | 18.9% |
| Round 3 | 77.6% | 15.0% | 19.3% |
| Round 4 | 75.6% | 14.9% | 19.3% |
| Round 5 | 76.7% | 14.8% | 18.5% |
| Round 6 | 77.7% | 14.9% | 18.9% |

(840 games a row, so a win rate is good to about 3 points.) The network gains ten points against its original and
the search's margin over it barely moves. The search disagrees with the network a little less often than it did,
and the trainings' own figures say the same thing from the other side: the network's distance from its target rose
from 0.19 in round 3 to 0.21 in round 7. What the search knows and the network does not is not being used up.

## Against networks that are not its ancestors

*Written and played after the verdict was read; not part of the rule.* Every group of the final block sets a
network against its own ancestor. To see whether the gain is more than a habit against one's own line, rounds 1, 2,
4 and 7 played the other two sealed networks on four new blocks of 420 seeds (20,160 games a round, none void), and
each is compared, game by game, with what its sealed ancestor scores against the same opponents
(`distill3_cross.py`).

| Round | Above its sealed ancestor, against the other two sealed networks | By network |
| --- | ---: | --- |
| 1 | +3.2 points (2.7 to 3.7) | 3.6, 3.3, 2.7 |
| 2 | +5.1 points (4.5 to 5.6) | 5.1, 4.8, 5.3 |
| 4 | +7.8 points (7.2 to 8.5) | 7.6, 7.6, 8.4 |
| 7 | +9.2 points (8.5 to 9.9) | 8.7, 10.1, 8.8 |

The gain holds in full against networks the chain never trained against: 9.2 points here, 9.7 against the ancestor.

## What the verdict means, and does not

- **It means** a train-on-search loop of this recipe keeps adding over seven rounds at a useful rate on this
  machine, which the first two attempts could not show for one round alone. The first attempt's NO_GO was a verdict
  on one round against a bar of five points; it stands as that.
- **It does not mean** the loop runs far. The step is shrinking, and the pilot cannot say where it stops.
- **It is not strength against people,** or against any player outside these networks' family. Every opponent here
  is one of the three sealed networks or a descendant of one.
- **One chain a network.** The ranges do not carry the luck of training. The three chains agree closely.

## What a longer loop would have to decide

Not started; these are the owner's decisions.

- **Run the same recipe longer,** from round 7. It needs a new seed range and its own stopping rule. At the last
  rounds' rate a point costs four to five hours.
- **Or first try to stop the step shrinking,** at a round's cost per trial, as development: keep earlier rounds'
  labels in each training (the second attempt's control gained from old labels); train the value head, which no
  round has touched; more labels a round; a larger search. None is tested.
- **The networks know 225 cards.** A loop makes them stronger pilots of those cards. It does not widen them, which
  the builder's second stage and M5 still need.

## Seeds, reproduce, files

Seeds are in [the rule](edison-distill3-rule.md#seeds). The after-verdict check used 95600000, 95610000, 95620000
and 95630000, 420 each.

```
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill3.py loop
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill3.py final
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill3.py verdict
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/distill/distill3_cross.py play
```

Reports are in `tests/edison/reports/distill3-2026-12-03/`: `verdict.json` and `final-table.txt` (the final block
and the rule's reading), `rule.json` (what the pilot began on), `rounds.json` (each label layer and training, with
the time of each step) and `cross-scores.json`. Games, rows and networks are in
`/home/mada/ygo-agent/build/edison-distill3-2026-12-03/` and are not committed. Round R's networks are
`train/round-R-<optimizer>/kept` there; rounds 1 and 2 are in the second attempt's directory.
