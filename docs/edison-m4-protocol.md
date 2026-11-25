# M4 exit protocol: does the builder recover and not harm known lists?

**Draft, November 25, 2026. Not frozen, and no game of this test has been played.** Three things are still open and
are marked **OPEN**: the round cap, the budget, and whether the archetype-denied arm is played. When they are settled
this file and the runner are hashed into a manifest before the first game, as in [M2](edison-m2-protocol.md) and
[M3](edison-m3b-protocol.md).

M4's exit, from [the roadmap](edison-roadmap.md): a search over legal decks, scored by playing the gauntlet, that
recovers or beats known-good lists on fresh seeds, with every generated deck passing production legality. The evidence
behind every choice here is in [edison-deckbuilder.md](edison-deckbuilder.md).

**What the verdict means.** `M4_EXIT_MET` says that the stage 1 builder, handed lists it has never worked on, wins
back what three planted cards cost, does not make an undamaged list worse, and writes only legal decks, with the
retrained Stage B networks as pilot on both sides. It says nothing about human play. In development the builder's
gains came largely from cutting cards these networks use badly (Book of Moon, Solemn Judgment, Heavy Storm), so a
pass is a statement about decks for this pilot.

The roadmap sketched a fast surrogate and successive halving. The evidence replaced both: nothing the networks give
cheaply ranks a list's cards, so the filter is the proposer, which reads how people build the archetype, and play
screens its proposals as factors instead of halving a field of candidates.

## The builder under test

[`builder.py`](../tools/edison/deckbuilder/builder.py) as it stands, with two changes that come from its second-round
study and are made before freezing:

- **Propose.** Eight cards to cut and eight known cards to add, from the 20 nearest placed lists in the
  [corpus](edison-corpus.md). Every placed list within 3 Main Deck cards of the list's undamaged original is denied to
  the proposer. Adds respect the Forbidden and Limited list. The Extra Deck and the list's size are kept.
- **Screen.** 48 versions, each carrying 2 to 4 of the cuts and as many adds. Each version plays every training list
  in both seats, 16 games a cell, the network rotating by opponent: 32,256 games a list.
- **Pick.** Regress version score on the cuts and adds carried. Pair best cut with best add, up to four pairs, while
  a pair's estimate exceeds twice its standard error.
- **Confirm.** The candidate and the current list on a second block of seeds, all three networks, 24 seeds a pairing:
  3,024 games each. *Changed:* three times the development study's games, because 1,008 could not resolve a
  2-point gain. The candidate is kept only if the whole 95% range of its gain is above zero. *Changed:* the bound is
  rounded to six places before the comparison.
- **Repeat** from a kept candidate. A list is finished when a round picks nothing, its candidate is not kept, or the
  round cap is reached. **OPEN: the cap.** Two or three; a third development round is playing as this is written and
  settles it.

Pilot: the three sealed Stage B networks (`checkpoint-2560`, optimizers 1702, 1703, 1704, code list v2), the same
network on both sides. Simulator: the certified r5 module.

## Lists

The 13 training lists no builder study has touched: `frog_monarch`, `g_diva_frog`, `g_diva_hero`, `g_dragon_turbo`,
`g_frog_otk`, `g_gigavise`, `g_hero_beat`, `g_lightsworn`, `g_lightsworn_fairy`, `g_quickdraw_plant`,
`g_vayu_turbo_ddev08`, `g_zombie_teledad`, `machina_gadget`. The other eight carried every development study.

They are not strangers to the method. Several share an archetype with a development list, the networks trained on
all 21, and all 21 are the field. What is new to the builder is the lists themselves, the damage and the seeds.

## Arms

| Arm | Start | Asks |
| --- | --- | --- |
| Recover | Each list with three Main Deck cards replaced by known, unrestricted cards it does not play, taken from other training lists and drawn afresh (generator tag `m4-exit`, not the sensitivity study's draw) | Does the builder win back the damage? |
| Undamaged | Each list as published | Does the builder leave a good list no worse? |

26 builds. Each ends with one built list.

## Final evaluation

After every build has finished, on a block of seeds no step has read. For each list its original **O**, its damaged
version **D**, the list built from the damaged version **R** and the list built from the original **U** each play
every training list in both seats with all three networks, 24 seeds a pairing, on shared seeds: 3,024 games a deck,
157,248 in all. A built list equal to its start is not replayed; its difference is zero.

A list's difference is the mean over its 42 pairing cells. An arm's figure is the mean over the 13 lists, with a
95% range from 10,000 resamples of the lists.

## Verdict

`M4_EXIT_MET` if all four hold, otherwise `M4_EXIT_NOT_MET` with the failing lines named:

1. **Repairs.** The range of mean R − D is wholly above zero.
2. **Recovers.** The lower end of the range of mean R − O is above −2.0 points. Two points is what one planted card
   cost in the sensitivity study, so this reads "within one bad card of the original".
3. **Does no harm.** The lower end of the range of mean U − O is above −1.0 point, and at most one of the 13 lists has
   U − O with a range wholly below zero (ranges within a list resample its 42 cells).
4. **Legal.** Every deck written by any step, 26 starts, every version, every candidate and every built list, passes
   production's deck check. The build stops on the first refusal, and a refusal is a failed test, not a rerun.

A builder that changed nothing would pass line 3 and fail line 1. One that swapped cards blindly would fail line 3.

**Void and missing games.** The analysis refuses to run with a cell missing or void. A void cell is replayed on its
own seeds by the resumable runner; if it is void again the test is reported `INCOMPLETE` with the cell named, and no
verdict is given.

## Readings

Reported beside the verdict whatever it is, and not part of it:

- Per list and arm: O, D, R, U, the differences and their ranges; how many built lists beat their original with a
  range above zero, and how many fall below it.
- How many of the 39 planted cards were proposed, picked and gone from the built list; cards changed from the start
  and cards differing from the original, artworks counted as the card they picture.
- Each round's sum of screened estimates, confirmed gain, and the final gain, to show how much the estimates overstate.
- Rounds and games each build used.
- Every card cut and added, so that a reader can see whether the changes are again timing cards out and monsters in.
- **Transfer.** O, R and U with M1's networks and with the heuristic on both sides, 1,008 games a deck and pilot,
  78,624 games. A gain that vanishes here is the pilot's habit and is said to be.
- **Archetype denied.** With every placed list of the list's own archetype denied to the proposer, how many planted
  cards it still offers as cuts and how many replaced cards as adds. No games. **OPEN:** whether to also play the
  Recover arm under that denial, about 8 hours more.

## Seeds

All unread: no file in the repository uses a seed in these blocks.

| Use | Block |
| --- | --- |
| Recover arm, screening and confirmation | 90400000 and 90410000, each round 20,000 further on |
| Undamaged arm, screening and confirmation | 90600000 and 90610000, each round 20,000 further on |
| Final evaluation | 90700000 |
| Transfer | 90720000 |

Development seeds for M4 were 89800000 to 89911343 and are not used again.

## What a pass would not claim

- That the built lists are better for a person. All three pilots are far below a good player, and the builder has
  favoured cards that need no timing.
- Anything about cards outside the 225 the networks know. That is stage 2 and needs a wider pilot.
- That the builder invents. Its proposals come from placed lists; play orders and prunes them.
- Anything about a field other than the 21 training lists at equal weight, or about Side Decks and matches.

## Cost

At the measured 27 games a second on 15 workers:

| Step | Games | Hours |
| --- | ---: | ---: |
| Round 1, 26 builds | 995,904 | 10.2 |
| Round 2, if every build continues | 995,904 | 10.2 |
| Round 3, if allowed, about half the builds | 460,000 | 4.7 |
| Final evaluation | 157,248 | 1.6 |
| Transfer | 78,624 | 0.8 |

**OPEN: the budget.** About 23 hours with a cap of two rounds and 28 with three, at full use of the machine. It can
be paused and resumed at any cell.

## Before freezing

1. Add the two arms, the fresh damage draw, the confirmation size, the cap and the final evaluation to the runner.
2. Independent review of the new code.
3. A rehearsal of every step end to end on development lists and development seeds, at a small size.
4. Check that each of the 26 starts passes production legality and has at least four proposals of each kind.
5. Hash this file and the runner into a manifest, commit it, and only then play.
