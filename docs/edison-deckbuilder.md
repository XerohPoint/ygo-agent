# Edison deck builder (M4)

Started November 17, 2026. **Nothing here is a test result.** This file holds the evidence gathered before any
builder exists, and the plan it leads to. The exit test will get its own protocol, fixed before its games.

M4's exit, from [the roadmap](edison-roadmap.md): a search over legal decks, scored by playing the gauntlet, that
recovers or beats known-good lists on fresh seeds, with every generated deck passing production legality.

## What the evidence says

Two studies. The first reads the 1.25 million held-out games [M3 Stage B](edison-heldout.md) already played. The
second played 105,840 new games on development seeds. Scripts are in `tools/edison/deckbuilder/` and summaries in
[`tests/edison/reports/m4-evidence-2026-11-17/`](../tests/edison/reports/m4-evidence-2026-11-17/).

### From the Stage B games: 747 builds against the heuristic

Each build's score is the network's win rate piloting it against the heuristic on the 21 training lists, 504 games.

| Question | Answer |
| --- | --- |
| Can play tell builds apart? | Yes. Builds differ by 9.4 points (standard deviation), and by 4.6 within an archetype, against 1.9 points of sampling noise. Split-half reliability is 0.95, and 0.79 within archetypes |
| Do the retrained networks and M1's rank builds alike? | Yes. Their scores correlate at 0.95 across builds and 0.87 within archetypes. The two share seeds, so some of that is shared luck |
| Does the pilot change a build's score? | A lot. The network's score with a build and the heuristic's score with the same build correlate at 0.47, though each is repeatable (0.95 and 0.96) |
| Does the opponent's pilot change it? | Little. The heuristic's score with a build against the heuristic and against the network correlate at 0.94 |
| Does tournament placement track the score? | No. Rank correlation 0.03; the 79 first-place lists score 76.1% and the rest 75.5%. Every list here made a top cut, so the range is narrow |
| Do card counts predict the score? | Yes. A ridge regression on Main and Extra copies of 581 cards has cross-validated R² 0.86, against 0.61 for the archetype's mean, and 0.66 on archetypes it never saw |

So a deck's measured strength is a property of the deck and its pilot together. The builder will find decks that are
strong in this network's hands, and it will pass over decks the network plays badly, whatever people do with them.

### Sensitivity: does play see a deck get worse?

Each of the 21 training lists was damaged four ways and every version met every training list in both seats, with
the same retrained network on both sides, on the same seeds as the undamaged list. 1,008 games per version.

| Damage | Mean change | 95% range over lists | Lists that fell |
| --- | --- | --- | ---: |
| 1 Main Deck copy replaced by a weak vanilla monster | −1.9 points | −2.4 to −1.4 | 21 of 21 |
| 3 copies | −6.3 | −7.6 to −4.9 | 21 of 21 |
| 6 copies | −10.8 | −12.4 to −9.2 | 21 of 21 |
| 3 copies replaced by cards the networks know, from other lists | −5.4 | −6.8 to −4.1 | 21 of 21 |

- **The signal is there and it scales.** Every list fell at every level, and all three networks agree (−1.6 to −2.2
  points for one copy).
- **One card is about two points.** One deck's change against its original, at 1,008 games each on shared seeds, has a
  standard error of 1.5 points. A single-card change therefore needs about 2,000 games a side to measure to a point.
- **Cost.** Network against network runs at 27 games a second on 15 workers, so that comparison takes about 75 seconds.
- **Off-archetype known cards hurt nearly as much as blanks**, so the networks do not rescue a bad card they know.

The undamaged lists average 49.9%, as they must when the same network plays both sides. In the network's hands the
strongest are Machina Control (69.3%), Diva Hero Beat (65.8%) and Hero Beat (61.3%); the weakest are Gladiator Beast
(31.4%), Frog OTK (32.0%) and Dragon Turbo (34.9%). Blackwing and Vayu Turbo, the most played archetypes in published
replays, sit between 44% and 55%. That ordering is the pilot-dependence above, seen from the other side.

## What follows for the design

1. **The score.** A deck's game-1 win rate when a retrained network pilots it against the field, with the same
   network piloting the field, in both seats, averaged over the three networks. The field is the 21 training lists
   under explicit weights: equal first, with a version weighted by archetype share in published replays reported
   beside it.
2. **Networks.** The retrained Stage B networks. They rank builds as M1's do, accept every legal card and vary less
   between runs.
3. **Stage 1 searches known cards only.** The networks know 225 cards by identity. A card outside those reaches the
   pilot as printed numbers, or for a Spell or Trap as nothing but its kind, so the builder would be scoring the
   pilot's ignorance. Stage 1 keeps a list's size and Extra Deck and swaps Main Deck copies for known cards.
4. **Stage 2 widens the pilot before the pool.** The corpus's placed lists play 581 cards. Training on those lists
   would make them all known, and is the route to a builder over the cards people play. It is a training experiment
   of its own, and M5 needs the same wider pilot.
5. **Search.** A surrogate on card counts ranks single-copy swaps; successive halving then spends games on the best
   of them against the current list on shared seeds (168, then 504, then about 2,000 games). The surrogate is refit as
   evaluations accumulate.
6. **Exit test,** to be fixed in a protocol before its games:
   - *Recover:* the builder is handed damaged versions of known lists and a fixed budget; its output must score
     close to the undamaged list on fresh seeds.
   - *Beat:* started from undamaged lists, its output must not be worse on fresh seeds, and the number that improve
     with a range above zero is reported.
   - *Legal:* every output passes production's deck check. That check refused a deck with 40 copies of one card and
     a 30-card deck, and passed all 84 damaged lists.

## What this will not be

- A ranking of decks for people. Scores are in the network's hands against the network.
- A view of the format beyond the field it is given.
- Anything about Side Decks or matches, which is M5.
- In stage 1, a builder over cards no training list plays.

## Reproduce

```
python tools/edison/deckbuilder/evidence.py extract
python tools/edison/deckbuilder/evidence.py analyze
python tools/edison/deckbuilder/sensitivity.py build
python tools/edison/deckbuilder/sensitivity.py run --workers 15
python tools/edison/deckbuilder/sensitivity.py analyze
```

Sensitivity seeds are 89800000 to 89803527. Large output is in `/home/mada/ygo-agent/build/edison-m4-2026-11-17/`.
