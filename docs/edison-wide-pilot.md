# Edison wider pilot: networks that know more cards

**Status: development, first round played December 8, 2026. By the reading stated beforehand, that knowing the added
cards helps is not shown, and the old lists are not harmed. A second look the same day: a card's learned row is
worth a great deal to these networks, so the new rows are worth teaching faster than a round teaches them. A trial
where the answer was known: league self-play that changes only chosen rows won back 70% of what blanking 112 known
rows had cost. The 116 new rows were then taught that way: by the reading stated beforehand they are taught, the
taught networks scoring 51.09% (50.65 to 51.52) against twins that read the new cards as unknown. The gain is
small, and it did not grow after round 1,280. On 88 human games the taught networks give the players' moves a
tenth of a point more probability than the twins and choose the players' move no more often.** The design and
each reading below were written before the games they read. Nothing here gives a verdict on strength.

The networks know 225 cards, the ones their 21 training lists play. Every other card reads one shared "unknown" row
and is played from its printed features. The owner's [archive of tournament matches](edison-position-loader.md) shows
what that costs: of 490 matches with both lists published, the networks know every Main and Extra Deck card in 134,
and every Side Deck card too in one. The owner decided on December 8 to add about 80 cards.

All strength here is against these networks, which are weak pilots. Nothing here is a statement about human play.

## Which cards

`tools/edison/wide/choose.py` picks them from the archive, one at a time: each time the card that completes the most
matches, a match counting once when its game 1 becomes fully known and once when all its games do. The 80 are in
[`cards.json`](../tools/edison/wide/cards.json).

| | Game 1 fully known | Every game fully known |
| --- | ---: | ---: |
| Now | 134 of 490 | 1 |
| With the 80 | 391 | 361 |
| With everything the added lists play | 392 | 369 |

Two other orders were looked at. Choosing for game 1 alone reaches 437 game 1s and 8 whole matches; choosing for
whole matches alone reaches 380 and 366. The mixed order was taken because the project needs both: game 1 is where a
human game can be replayed exactly, and Side Deck cards are what the side-deck advisor will have to play.

## Which lists

A card is known by being played: a training list must hold it in its Main or Extra Deck. The 21 training lists stay.
51 lists from the [committed corpus](edison-corpus.md) are added, chosen so that each of the 80 cards is held by two
lists where two exist (four cards have one). They are in [`lists.json`](../tools/edison/wide/lists.json).

- **Sided lists.** 36 of the 51 are a corpus list with some of its Side Deck cards added to its Main Deck and nothing
  taken out. Many of the 80 are Side Deck cards that no corpus list plays in its Main Deck (Pulling the Rug, Mask of
  Restrict, Light-Imprisoning Mirror and others), and what a player takes out for them is in no source. Adding
  without removing assumes nothing, keeps the list legal, and makes it 41 to 44 cards. It is a training list, not a
  claim about how anyone sided. All 36 pass production legality.
- **More than 80.** The added lists play 36 other cards the networks did not know, so 116 cards become known
  (118 card ids, two of them second artworks). No token becomes known that was not already.
- **What has run in the engine.** The corpus soak played every legal corpus list, so every card that a corpus list
  holds in its Main or Extra Deck has been through the engine. Cards that sat only in Side Decks have not. Before
  any label game the 51 lists are soaked for crashes and engine diagnostics. A list that crashes is taken out and
  reported; this work does not patch the engine.
- **What is not checked.** That each added card behaves as its Edison ruling says. Certification covers 619 cases,
  few of them about these cards.

## How a network is widened

A network's identity table has a row for every card in the code list, and a map sends each card to the row it
reads. Widening changes the map and copies the unknown row into each newly known card's row. The widened network
gives the same output as before on every position, exactly: it has a place to learn each card and has learned
nothing yet. This is checked, in JAX and in the native pass, before anything else is done.

Checkpoints are bound to their identity map by hash and fail closed. The frozen files of earlier rules are not
edited: the wide map and the wide list registry are a separate file and module, switched on for a whole process
tree, and a process that misses the switch cannot load a wide checkpoint.

### The widening, tested (December 8)

`tools/edison/wide/test_wide.py`, three minutes, run twice (by the subagent that wrote it and again by the lead)
with the same result. The switch is an environment variable and a start-up hook (`tools/edison/wide/site/`); `run.py`
runs any tool under it.

| Check | Result |
| --- | --- |
| Switch off | The 21 lists and the old map, byte for byte, with or without the hook's directory on the path |
| Switch on, in child processes of both interpreters | 72 lists and the wide map. An independent recomputation of the map agrees on all 4,042 ids |
| Every way of half-switching | Refused: the variable without the hook, the hook with code list v1, a widened checkpoint under the old map, an old one under the wide map |
| Old cards | No id known before reads another row. 365 ids known (247 before), 341 rows (225), the same 7 tokens |
| Newly known | Exactly the 80 and the 36 |
| Same outputs, JAX | 43,533 positions from 204 games of the added lists, 36,720 holding a newly known card: every logit and value equal, bit for bit, in all three networks |
| Same games, native | 612 games without search by the pinned binary, original against widened files: identical move for move |
| Control: new rows zeroed instead of copied | Outputs differ on the positions holding a new card and only there; 509 of the 612 games differ |
| Soak of the 51 added lists | 19,584 duels on the certified module, three kinds of play: no crash, no diagnostic, none void |

In the soak five of the 80 were never chosen as an action's card (Ojama Knight, D.3.S. Frog, Sanwitch, Elemental
HERO Magma Neos, Ojama King) and Musician King three times: Fusion monsters mostly, which the tally may not count
when they are picked inside another card's selection. The engine has barely exercised them either way.

## The first wide round

It starts from the three `kept-all` networks of the [round-8 comparison](edison-distill4.md), the strongest so far.

1. **Labels,** on the widened networks: two layers as in the loop pilot (the search plays one seat; the search
   watches), 408 ordered list pairs a layer and both seats, 1,632 games. Every pair holds an added list. The pinned
   binary plays from a registry of exactly 21 lists, so the pairs are drawn in 17 groups: each group is three added
   lists, each added list in one group, and 18 others drawn by seed from the remaining 69. In its group each of
   the three is first in four pairs and second in four, against lists drawn from the group's other 20. The old
   lists' own pairings come from the kept rows.
2. **Training,** by the `kept-all` recipe: the new rows and the rows of rounds 3 to 8, four epochs, value head held.
   Two sets, one run each:
   - `wide`: the widened networks.
   - `narrow`: the same networks not widened, trained on the same rows. The added cards stay on the unknown row.
     The labels fit it too, because the widened networks that made them were then identical to it.
3. **Games without search,** by the pinned binary, three networks, both seats, twelve blocks of seeds:
   - **A.** `wide` against `narrow` on 408 ordered pairs that each hold an added list, drawn as the label pairs
     are, by a seed of their own.
   - **B.** `wide` against the start networks on the 420 ordered pairs of the 21 old lists.
   - **C.** `wide` against the start networks on A's pairs. `narrow` against the start on A's pairs.

   The binary takes one identity map a run, so for these games `narrow` and the start networks are widened after
   the fact: each added card's row becomes a copy of the unknown row as that network now has it. That is the same
   network, output for output (the widening test below shows it exactly), so `narrow` still means a network that
   reads every added card as unknown.

## How it is read

Each number with a 95% range from resampling its list pairs (408 for A and C, 420 for B).

- **Knowing the cards helps:** A's range is wholly above 50%.
- **It does not:** A's range is wholly below 50%. **Not shown** otherwise.
- **The old lists are not harmed:** B's range is not wholly below 50%.
- C is shown beside them: how much one round on the wider lists adds, with and without the cards' own rows.

If the cards help and the old lists are not harmed, the loop goes on with the wide networks and all 72 lists. If it
is not shown, the next step is more rounds before a second reading, since one round gives an added list about a
third of the label games an old list had each round. If it harms, widening is done some other way.

## Known limits, before any game

- One round, one training run a set.
- An added list is in about 55 label games; an old list was in 160 a round. Rare cards in it are seen less still.
- A card held by one or two lists is learned in those decks only.
- `narrow` is a fair twin only for this round: it shares the labels because the start networks are identical.
- The search is given the opponent's list, as everywhere so far.
- Pairs with an added list are new to both sets, so A and C have no earlier number to stand beside.
- Whether a wide network agrees more often with what tournament players did is the measure this is for. It needs
  the matcher that replays human games, which is not finished.

## Seeds

99000000 to 99999999 are this work's. No file in the repository used them before.

| Use | Seeds |
| --- | --- |
| Soak of the added lists | 99050000 onward |
| Pair draws | 99070000 (labels), 99071000 (games) |
| Labels, the search plays | 99080000 onward |
| Labels, the search watches | 99085000 onward |
| Games | 99200000, 99210000, … 99310000, a seed a list pair |
| The check that a trained `narrow` network plays the same when widened | 99205000 onward |
| What a learned row is worth: the draw of the half, and the games | 99072000; 99400000, 99410000, … 99510000 |
| A better start for a new row: the games | 99600000, 99610000, … 99710000 |
| Can self-play teach a row: the games against the start | 99730000, 99740000, … 99840000 |
| Rows-only self-play training | 101000000 to 103999999: the trial 101000000 onward; the new rows 102000000, 102300000 and 102600000 onward, a base a network |
| The new rows, taught by self-play: the games against the twin, and the check on old lists | 104000000, 104010000, … 104110000; 104900000 onward |
| The tools' own tests | 99900000 to 99999999 |

## Result

Labels: 1,632 games on the widened start networks, none void, no row dropped, 106,541 decisions. Where the search
played one seat it won 75.5% of the games (616 of 816); on the old lists alone it was 74.4% a round earlier. Each
network trained on 258,000 to 268,000 rows, its own and the kept ones, for about 4,100 updates. All 116 newly known
rows were met in the new rows and moved in every `wide` network. The trained `narrow` networks play the same when
widened: 144 games of 144 identical. Games without search: 118,368, none void. Reports are in
`tests/edison/reports/wide-2026-12-08/`.

| | Score | Reading |
| --- | --- | --- |
| **A.** `wide` against `narrow`, pairs holding an added list | 50.05% (49.72 to 50.36) | **not shown** |
| **B.** `wide` against the start networks, the old lists | 50.96% (50.55 to 51.36) | **the old lists are not harmed** |
| C. `wide` against the start, A's pairs | 51.14% (50.75 to 51.53) | |
| C. `narrow` against the start, A's pairs | 50.76% (50.37 to 51.14) | |
| C. `wide` less `narrow`, game by game | +0.38 points (0.02 to 0.74) | |

- **Knowing the added cards made no difference that these games show.** Head to head the two sets are level in
  every way the table cuts them: by network 50.5, 49.8 and 49.9%, and in seven blocks of twelve above 50.
- **C's difference leans the other way and is not the reading.** Against the start networks `wide` scores 0.38
  points more than `narrow`, and that range just clears zero. It is above in two networks of three (+0.7, −0.2,
  +0.6) and one block of the twelve gives +2.2. A was stated as the measure, and A is level.
- **The round did its ordinary work on the old lists.** 50.96% against the start is a round's step, though this
  round gave the old lists few label games of their own: an old list was in 0 to 9 of the 408 label pairs, one of
  them (`g_gladiator_beast`) in none. The round before, by the same recipe on the old lists only, stepped 51.49%
  on other seeds.
- **A round on the wider lists helps on them with or without the cards' rows:** both `wide` and `narrow` beat the
  start on A's pairs.

Two looks that were not stated beforehand (`tools/edison/wide/round_look.py`):

- **By who pilots what.** 293 of A's pairs set two added lists against each other, and there `wide` scores 50.12%
  (49.73 to 50.50). In the other 115 an added list meets an old one: piloting the added list `wide` scores 39.8%,
  and `narrow` piloting it in the same pairs scores 40.1%. No sign in either role. The added lists lose to the old
  ones about 60 to 40 whichever network pilots them. Whether that is the lists (36 of them carry Side Deck cards
  in the Main Deck) or the piloting is not told apart.
- **How far the new rows moved.** After the round a newly known card's row sits 0.20 to 0.23 from the unknown row
  (the median over the 116, in each network). Two cards known all along sit about 4.1 apart, and a card's nearest
  other card is about 2.5 away. The round moved a new row by about 0.15 and an old row by about 0.10. So a `wide`
  network still reads an added card very nearly as it reads an unknown one, and a level A is what that would give.

## What follows, and what this does not show

- By the rule above the next step is more rounds before a second reading. `narrow` was a fair twin for this round
  only, so a second reading needs its design written first: what the wide line is compared with after several
  rounds.
- The row distances say plain rounds teach a card's identity slowly: at this rate a new row would need many rounds
  to stand as far from the unknown row as known cards stand from each other. The old rows got there in the
  original training by self-play, over far more games than the labels give. A faster way to teach the new rows
  (self-play on the 72 lists, or a larger step for the new rows alone) is a design question this round raises and
  does not answer.
- Nothing measured counts against going on with the wide networks: they are level with their twin and they step
  on the old lists as before. They also let a human game from the archive be replayed with its cards known, which
  the measure this work is for needs.
- One round, one training run a set. A difference of a few tenths of a point between `wide` and `narrow`, either
  way, would not have been seen.
- Whether a wide network agrees more often with what tournament players did is still not measured.

## What a learned row is worth: a look, designed before its games

The first round leaves two explanations for a level A: a card's own row matters little to these networks, or it
matters and one round has not taught it. They call for different next steps, and a cheap measure tells them apart
on cards whose rows are fully learned. Take a start network and make known cards read as the added cards do: each
chosen row is replaced by a copy of the unknown row. Then play it against the same network left whole, on the old
lists (`tools/edison/wide/row_worth.py`).

- `blank-all`: all 225 rows the networks knew before the widening.
- `blank-half`: 112 of the 225, drawn once by seed 99072000 for all three networks.

Each set plays the start networks, network k against k, both seats, on the 420 ordered pairs of the old lists and
twelve new blocks of seeds (99400000, 99410000, … 99510000): 30,240 games a set, without search, by the pinned
binary. Each score is given with a 95% range from resampling the list pairs. Stated before any of these games:

- **Rows are worth teaching faster** if `blank-half`'s range is wholly below 49%: half the cards read as unknown
  then costs more than a round of the loop adds. A level A would then most likely mean the new rows are not learned
  yet, and a faster way to teach them is worth designing.
- **Rows carry little** if `blank-all`'s range reaches 49% or above: the networks play nearly as well from printed
  features alone. Widening would then matter for replaying and reading human games, and not for strength.
- Anything else is reported as lying between.

Known limits, before the games:

- A blanked network was trained with those rows and leans on them. A network that never had them would have
  learned to make do with the printed features. So this is an upper bound on what a row is worth.
- ~~The unknown row was hardly trained before this round: every card of the 21 training lists is known.~~
  **Corrected after the games, the same day: that was wrong.** The sealed networks were trained with identity
  dropout ([learner report](edison-learner.md#code-list-v2-and-identity-dropout)): in three training games of four
  a random share of the known cards was hidden behind the unknown row. So the unknown row is a trained row, made
  to stand for a card, and these networks have practised playing with cards hidden. The seven rounds of search
  labels since then used no dropout. An added card reads that same row, so the comparison is like for like.
- Seven of the 225 rows are tokens'. One draw of the half. One network family.
- Play without search only. What a row is worth to the search is not measured.

The tool's own smoke run (six list pairs, 36 games a set, seeds 99996000 onward) was seen before this was committed.
It is not part of the result.

### Result of the look

60,480 games, none void. Reports are beside the round's, named `row-worth-*`.

| Set | Against the same network left whole | By network |
| --- | --- | --- |
| `blank-all`: all 225 rows read as unknown | 32.31% (31.61 to 32.99) | 31.9, 32.1, 33.0 |
| `blank-half`: 112 rows read as unknown | 39.38% (38.78 to 39.99) | 39.8, 38.8, 39.6 |

**By the reading: rows are worth teaching faster.** A network that reads half its cards as unknown loses about
three games in five to itself, in every network and every block. A round of the loop adds about one point.

- So the level A of the first round is not evidence that knowing the added cards is worth little. It says the
  round did not teach them: the new rows had moved a twentieth of the way to where known rows stand.
- It is an upper bound, as said beforehand, but a closer one than the limits above made it sound. The sealed
  networks were trained with cards hidden in most games (see the correction above), so they had learned to make
  do, and a network reading half its cards as unknown still loses ten points to itself. What the rounds of search
  labels since, which hid nothing, added to that reliance is not measured.
- The added lists' 40% against the old lists in the first round is the size this would predict for lists piloted
  half blind. That is a likeness, not a finding: those lists may also be weaker decks.
- What follows for the design: plain rounds of labels move a row far too slowly, and a second reading after a few
  more of them would most likely be level again. The new rows need their own training: self-play on the 72 lists
  as the old rows had, or search labels with a larger step for the new rows alone, or both. That design is the
  next piece of this work and is not written yet.

## A better start for a new row: a look, designed before its games

A new card's row starts as a copy of the unknown row. (As first written this said no game had trained that row.
That was wrong, see the correction above: it was trained by identity dropout to stand for any hidden card, which
makes it a reasonable start already and the other starts below less likely to beat it.) The look above gives a way to test
other starts on cards whose true rows are known. Take the 112 rows of `blank-half`. Fill each from the 113 rows
left whole, by a rule that uses only what is printed on the card, and play the network against itself left whole
(`tools/edison/wide/row_init.py`). A start that wins back part of the ten points `blank-half` loses can be given
to the 116 new cards at no cost in games.

| Set | Each of the 112 rows becomes |
| --- | --- |
| `blank-half` | the unknown row (played again on these seeds) |
| `mean` | the mean of the 113 rows |
| `kind-mean` | the mean of the rows of its kind: monster, Spell or Trap |
| `nearest` | the row of the nearest of the 113 by printed features: kind, card type bits, attribute, race, level, ATK, DEF, and whether the two share an archetype code |
| `ridge` | a ridge regression from the same features to the row, fitted on the 113 |

The features are the card database's, fixed in the tool before any game. Each set plays the start networks as in the
look above, on twelve new blocks of seeds (99600000, 99610000, … 99710000). Read, for each of the four starts: its
score less `blank-half`'s, game by game, with a 95% range from resampling the list pairs.

- **A start is worth using** if that range is wholly above +2.5 points, a quarter of what `blank-half` lost.
- Otherwise it is not shown to be.

Known limits, before the games: the 113 rows left whole come from the same 21 lists as the 112, so a held-out card
often has a sibling of its own archetype to borrow from, which many of the 116 new cards (Side Deck cards mostly)
do not. Four starts are read on the same blocks with no allowance, and the best of four is flattered. A start is
only where training begins: this does not show how fast a row then learns.

Seen before this was committed: the tool's smoke run (six list pairs, seeds 99997000 onward, not part of the
result), and how far each start lands from the true rows. That distance is about 3 for every start (the unknown
row 3.1 to 3.4, the mean 2.8 to 3.1, the nearest card 3.9 to 4.2, ridge 3.1 to 3.2), where a row's own length is
about 2.9. So no rule here predicts a row from what is printed, and the games are expected to show little. They
are played as designed, for the record.

### Result of the look

151,200 games, none void. Reports are beside the round's, named `row-init-*`.

| Start | Against the network left whole | Less `blank-half`, game by game |
| --- | --- | --- |
| `blank-half` (the unknown row) | 39.11% (38.54 to 39.70) | |
| `mean` | 38.49% (37.93 to 39.03) | −0.63 points (−1.25 to −0.01) |
| `kind-mean` | 38.23% (37.65 to 38.81) | −0.88 (−1.51 to −0.25) |
| `ridge` | 36.65% (36.07 to 37.24) | −2.47 (−3.08 to −1.84) |
| `nearest` | 31.00% (30.27 to 31.74) | −8.11 (−8.88 to −7.34) |

**No start is worth using; every one is worse than the unknown row,** and borrowing the nearest card's row is much
worse: a card read as another card is played as that card. The unknown row was trained to stand for a hidden card
and nothing built from what is printed does better. A new card's row should keep starting as a copy of it, and what
the card does has to be learned from games. `blank-half` on these new seeds scores as it did before (39.4%).

## Can self-play teach a row: a look, designed before its games

The rows the networks know were learned in league self-play, not from search labels. `tools/edison/wide/rows_train.py`
is that trainer (the learner's own loss, update and league, imported unchanged) started from a trained network and
allowed to change only chosen rows of the identity table. Every other number stays the start's, bit for bit, which
each saved checkpoint is checked for. So a position holding none of the chosen cards is played exactly as before,
and training the 116 new rows this way cannot harm games between two old lists. Its tests (28 checks, three
minutes) pass.

Before it is spent on the new cards it is tried where the answer is known: the 112 rows of `blank-half`, on the 21
old lists. The start is `blank-half` of network 1702, which scores 39.8% against itself left whole. Three runs of
640 rounds (12 cells of 8 games a round, the league as the learner had it), differing only in learning rate:
3e-4 (the learner's), 3e-3 and 1e-2. The tool's six-round smoke run at 3e-4 moved a row 0.015 a round with the
update's own limits never engaging, which is why two faster rates are tried.

Snapshots at rounds 80, 160, 320 and 640 play network 1702 left whole, both seats, on the 420 ordered pairs of the
old lists and twelve new blocks of seeds (99730000, 99740000, … 99840000), 10,080 games a snapshot, as does
`blank-half` itself (`rows_eval.py`). For each snapshot: its score less `blank-half`'s game by game, with a 95%
range from resampling the list pairs, and the share of `blank-half`'s loss won back.

- **Self-play teaches rows** if at round 640 some run's range is wholly above +2.5 points, a quarter of the loss.
  The 116 new rows are then trained the same way, at the rate that won back most, from all three networks, and
  read against their twin on pairs holding an added list, by a design written before those games.
- **Too slow at this budget** otherwise.

Known limits, before the games:

- One network. The rate is chosen on the same games that show it works.
- This flatters the new cards' case. The rest of the network was trained together with these 112 rows and still
  expects them; it never met the new cards' rows. And every old list holds a blanked card, so every game teaches,
  where a new card is in two to a few of 72 lists.
- The value head is frozen with everything else and was fitted to the network left whole.
- Training seeds are 101000000 onward, a new range (101000000 to 103999999 is this trainer's; its tests use
  103900000 onward). No file in the repository used it before.

### Result of the look

By the reading above, **self-play teaches rows**: at round 640 the runs at 3e-4 and 3e-3 are both wholly above +2.5
points. 30,720 evaluation games a round of snapshots and 10,080 for `blank-half`, none void. On these seeds
`blank-half` scores 40.39% (39.48 to 41.30) against network 1702 left whole, a loss of 9.61 points.

Score against network 1702 left whole:

| Learning rate | Round 80 | Round 160 | Round 320 | Round 640 |
| --- | ---: | ---: | ---: | ---: |
| 3e-4, the learner's | 42.51% | 44.08% | 45.51% | 47.10% |
| 3e-3 | 43.66% | 45.92% | 46.08% | 46.22% |
| 1e-2 | 41.42% | 43.77% | 41.13% | 41.96% |

At round 640, less `blank-half` game by game:

| Learning rate | Points won back | 95% range | Share of the loss | Median distance a row moved | Median distance from its true row |
| --- | ---: | --- | ---: | ---: | ---: |
| 3e-4 | +6.71 | +5.55 to +7.86 | 70% | 1.5 | 3.3 |
| 3e-3 | +5.83 | +4.56 to +7.12 | 61% | 5.7 | 6.0 |
| 1e-2 | +1.58 | +0.38 to +2.76 | 16% | 10.8 | 10.8 |

- **The learner's own rate won back most, and was still climbing** when it stopped: +2.12, +3.70, +5.12, +6.71 at
  rounds 80, 160, 320 and 640. So the new rows are trained at 3e-4.
- **Ten times that rate is faster early and then stops** near 46%. Thirty times is unstable: it rose to 43.8% and
  fell back.
- **The rows did not go back to where they were.** At 3e-4 a row ends 1.5 from the unknown row it started as and
  still 3.3 from the row the network was trained with, which itself sits about 4 from the unknown row. The games
  were won back with other values. At the faster rates the rows run far from both.
- The limits stated above stand: one network, a rate chosen on the games that show it works, and a setting that
  flatters the new cards' case.

Scores and the table are in `tests/edison/reports/wide-2026-12-08/` (`rows-trial-scores.json`,
`rows-trial-table.txt`); the runs are under `/home/mada/ygo-agent/build/edison-wide-2026-12-08/rows-train/`.

## The new rows, taught by self-play: designed before its games

The 116 new rows of each widened start network (1702, 1703, 1704) are trained by `rows_train.py`, each network on
its own, everything but those rows frozen. A new row starts as a copy of the unknown row.

- **Rate:** 3e-4, the rate that won back most in the trial.
- **Lists:** all 72. Every cell's first list is drawn from the 51 added lists (`--focus-fraction 1`), its second
  from all 72. A game between two old lists shows no new card and can teach a new row nothing.
- **Rounds:** 1,920, of 12 cells of 8 games, the league as the learner had it. By the tool's plan a new row is then
  in a median of about 1,000 cells where the learner pilots a list holding it (fewest 477), where the trial's rows
  had a median of 955 in 640 rounds. A new card is in fewer lists, so the same exposure takes three times the
  rounds.
- **Seeds:** bases 102000000, 102300000 and 102600000 for networks 1702, 1703 and 1704; a run uses 184,320 seeds.
- Snapshots every 320 rounds.

It is read by `rows_new_eval.py`. Each taught network plays its twin, the widened start it came from, whose new
rows are still the unknown row. Both seats, on the first round's 408 ordered pairs that hold an added list, twelve
new blocks of seeds (104000000, 104010000, … 104110000): 29,376 games for the three networks. The score is given
with a 95% range from resampling the list pairs, by network, by block, and by whether the taught network pilots an
added list or an old one.

- **The new rows are taught** if at round 1,920 the range is wholly above 50%. The taught networks are then the
  wide line's start for its next round of labels, by a design written before those games.
- **The teaching harms** if it is wholly below 50%. **Not shown** otherwise.
- **The old lists must be untouched.** Before the games, on 24 pairs of old lists in both orders, each taught
  network in both seats must play the same games, record for record, as its twin in both seats (144 games, seeds
  104900000 onward). One difference stops the tool. In its smoke run the check passed for networks trained this
  way and failed, as it should, for one changed elsewhere.
- Rounds 640 and 1,280 are played the same way and shown beside it. They are not the reading.

Known limits, before the games:

- The rate and the number of rounds come from one network in the trial, where the rest of the network had been
  trained with the rows it was missing. Here it never met them.
- The twin differs only in the new rows. A score above 50% says the taught rows beat the unknown row in these
  networks' hands. It does not say the networks play the added lists well: in the first round they scored about
  40% piloting an added list against an old one.
- No list is held out: self-play uses all 72 lists, the pairs read among them, on other seeds.
- The value head is frozen and was fitted on the 21 old lists.
- A card held by one or two lists is learned in those decks only.
- Seeds 104000000 to 104999999 are new to the repository and are this reading's.

### Result (December 8)

**The new rows are taught**, by the reading above: at round 1,920 the taught networks score 51.09% against their
twins, range 50.65 to 51.52, wholly above 50%. No game was void. The old lists are untouched: at each of the three
moments all 144 check games are the twin's, record for record.

| | Round 640 | Round 1,280 | Round 1,920 (the reading) |
| --- | ---: | ---: | ---: |
| Taught against twin, 29,376 games | 50.64% (50.25 to 51.04) | 51.28% (50.86 to 51.70) | 51.09% (50.65 to 51.52) |
| Network 1702 | 50.91% (50.29 to 51.54) | 51.87% (51.17 to 52.58) | 51.07% (50.40 to 51.75) |
| Network 1703 | 50.58% (49.97 to 51.21) | 51.06% (50.36 to 51.78) | 51.10% (50.37 to 51.83) |
| Network 1704 | 50.43% (49.75 to 51.11) | 50.90% (50.22 to 51.56) | 51.10% (50.38 to 51.85) |
| Both lists added, 21,096 games | 50.83% (50.35 to 51.32) | 51.55% (51.04 to 52.10) | 51.31% (50.76 to 51.87) |
| Taught pilots an added list against an old one, 4,140 | 40.12% (36.84 to 43.45) | 40.97% (37.71 to 44.32) | 41.18% (37.99 to 44.54) |
| Taught pilots an old list against an added one, 4,140 | 60.17% (57.05 to 63.19) | 60.17% (57.00 to 63.26) | 59.88% (56.55 to 63.14) |
| Blocks of twelve above 50% | 10 | 12 | 11 |
| New rows' distance from their start, median (largest), by network | 1.06 (3.40), 1.01 (3.71), 1.21 (3.46) | 1.60 (5.26), 1.51 (4.91), 1.82 (4.68) | 2.10 (6.22), 1.94 (5.85), 2.25 (6.18) |

What it says, and what it does not:

- The taught rows beat the unknown row in these networks' hands by about one point in a hundred games (0.65 to
  1.52). All three networks agree at round 1,920, each with its own range above 50%.
- **The gain stopped growing.** It doubled from round 640 to 1,280 and did not rise from there to 1,920 (51.28%,
  then 51.09%, ranges overlapping), while the rows went on moving away from their start. More rounds of this
  training are not expected to add much; that is a reading of three points, not a test.
- **It is small beside the trial.** There the same training won back 6.7 points of a 9.6-point loss, on rows the
  rest of the network had been trained with. Here the rest of the network has never met these cards, and only the
  rows may change. The two figures are not the same measure: the trial's was half the known cards on all pairs,
  this is 116 cards on pairs holding an added list.
- **The networks still play the added lists badly.** Piloting an added list against an old one, a taught network
  scores 41%, the same as its twin does from the other side (the two rows of mixed pairs average 50.5%). Teaching
  the rows did not touch that gap; it is the rest of the network that has not learned these decks.
- The reading is at round 1,920, so those snapshots are the taught networks. Round 1,280 scored a little higher
  on the same games; taking it for that would be choosing on the games that read it.

The taught networks (round 1,920) are the wide line's start for its next round of labels, by a design to be
written before those games. Scores are in `tests/edison/reports/wide-2026-12-08/` (`rows-new-scores-r640.json`,
`rows-new-scores-r1280.json`, `rows-new-scores-r1920.json`); the runs are under
`/home/mada/ygo-agent/build/edison-wide-2026-12-08/rows-train/new-170{2,3,4}` and the games under `rows-eval/new`.

### The measure this was for: tournament players' moves (December 8)

The [position loader's report](edison-position-loader.md) reads 88 human games the engine follows cleanly and asks,
at each decision the log establishes, what the networks would play. By a reading stated before those runs, the
taught networks give the player's move more probability than their twins where a list holds a newly known card:
+0.12 points (0.03 to 0.23) over 2,722 decisions in 62 games. Their move is the player's no more often (−0.15
points, −0.54 to +0.27); the two sets differ in 46 of those decisions. In the 26 games with no newly known card
they agree exactly.

So the new rows are taught by both readings and are worth almost nothing by either. What separates these networks
from tournament players is not which cards they know: at main-phase decisions where the player stops, the networks
go on three times in four, with the old cards and the new alike. A next round of labels on the wide line would
teach the new decks slowly and would not touch that. The wide line is therefore held where it is, taught networks
kept, until the stopping habit has been looked into; that look is designed in the loader's report.

That look is done (December 8): a search of 512 playouts over every option does not prefer the players' stop,
so labels neither teach stopping nor teach against it. The wide line's next round no longer waits on that
question; it is a separate choice of where the machine's time goes.
