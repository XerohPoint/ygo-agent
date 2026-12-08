# Edison wider pilot: networks that know more cards

**Status: designed December 8, 2026, before any wide network was made or trained. The widening is built and passes
its tests; no wide network is trained yet. Development only: nothing here gives a verdict.**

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
| The tools' own tests | 99900000 to 99999999 |
