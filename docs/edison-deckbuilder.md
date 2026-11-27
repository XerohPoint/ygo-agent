# Edison deck builder (M4)

Started November 17, 2026. This file holds the evidence gathered before any builder existed, the plan it led to,
and at the end [the exit test's result](#the-exit-test-met-november-26-2026): **M4's exit is met.** Everything
before that section is development evidence, not a test result. The exit test was fixed in
[its own protocol](edison-m4-protocol.md) before its games.

M4's exit, from [the roadmap](edison-roadmap.md): a search over legal decks, scored by playing the gauntlet, that
recovers or beats known-good lists on fresh seeds, with every generated deck passing production legality.

## What the evidence says

Eight studies. The first reads the 1.25 million held-out games [M3 Stage B](edison-heldout.md) already played. The
second played 105,840 new games on development seeds. The third asks what, short of playing every candidate, can
tell which card in a deck is wrong. The fourth played 129,024 more games to see whether play can pick the right
swaps from a short list, and the fifth played 258,048 on a second form of that screen. The sixth ran that second
form from two other starting points, 516,096 games, and the seventh replayed its built lists with other pilots. The eighth ran a second and a third round from the
fifth's repaired lists, 407,232 games.
Scripts are in
`tools/edison/deckbuilder/` and summaries in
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

### What finds the wrong card cheaply?

The damaged lists make a test with a known answer: the 3-vanilla lists hold two planted cards each (42 in all) and
the 3-known-card lists hold three (63). A signal is useful if it puts planted cards at the bottom of a list's cards,
or ranks the swap that undoes the damage near the top of the roughly 4,000 single-copy swaps a list allows.

| Signal | Cost | Vanilla lists | Known-card lists |
| --- | --- | --- | --- |
| Card-count model fit on the Stage B games | none | The undoing swap's median rank is 785. In no list is it in the top 16 | Median rank 330; top 16 in 3 of 21 lists |
| Win rate in games where the pilot held the card, minus the rest, at 1,008 games a list | the list's own games | 15 of 42 planted cards among the five lowest marks; chance is 8 | 19 of 63; chance is 12 |
| The networks' value of the opening hand, 4,096 deals a list, regressed on the hand's cards | no game | 7 of 42 among the five lowest; chance is 8 | 9 of 63; chance is 12 |
| Nearest placed lists: the 20 corpus lists sharing most Main Deck cards, and what they play that the list does not | none | An undoing swap in the top 16 in 18 of 21 lists, and ranked first in 11 | Top 16 in 14 of 21, first in 4 |

The last row leaves out every corpus list within 3 cards of the undamaged original. With the whole archetype left
out instead, it falls to 7 and 1 of 21.

- **The roadmap's fast surrogate does not exist at the level of one card.** The card-count model predicts whole lists
  well (correlation 0.94 with the 21 lists' network-against-network scores) but gives an unseen card the average
  card's value and knows nothing of what belongs with what.
- **The value head sees a blank and misses a misfit.** Mean opening value falls with the vanillas, by about a fifth of
  the measured fall in win rate, and does not move for the known-card swaps (−0.2 points against a measured −5.4).
- **Held-card win rates carry a real but faint signal**: planted cards average 5.7 points below the rest, under
  noise of 3 to 4 points a card. More games would sharpen it; it is free with any games played.
- **How people build the archetype is by far the best proposer**, and it is not a measurement. It says what to try;
  only play says whether the try was good.

One of the 42,336 games replayed for the held-card study ended differently from the sensitivity study's (176
decisions against 122, a different winner). The two loops evaluate the network one decision at a time and in batches.
The cause was not traced.

### Screening: can play pick the right swaps from a short list?

Four of the lists damaged with three known cards were chosen before any result: Blackwing, Diva Hero Beat, Gladiator
Beast and Machina Control. Each got 16 single-copy swaps from the nearest placed lists, with near lists left out as
above. 48 versions of each list carried a random handful of those swaps, 2.7 on average, and every version met every
training list in both seats on shared seeds: 672 games a version, 129,024 in all, none void. A least-squares fit of
version score on the swaps carried gives each swap a value, with a standard error of 0.8 points.

The three best swaps that fit together were then applied, and the repaired list played on the sensitivity study's
seeds, which the screening never used, with all three networks. 1,008 games a list.

| List | Undamaged | Damaged | Repaired | Repaired − damaged | Repaired − undamaged | Sum of the applied estimates |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Blackwing | 44.4% | 40.5% | 51.7% | +11.2 (8.7 to 13.8) | +7.2 (4.6 to 10.1) | +11.7 |
| Diva Hero Beat | 65.8% | 54.4% | 65.1% | +10.7 (7.7 to 13.7) | −0.7 (−3.1 to 1.7) | +11.5 |
| Gladiator Beast | 31.5% | 28.7% | 36.4% | +7.7 (5.4 to 10.3) | +5.0 (1.7 to 8.1) | +9.3 |
| Machina Control | 69.4% | 57.9% | 61.9% | +4.0 (1.3 to 6.7) | −7.4 (−10.7 to −4.2) | +8.4 |

- **Screening orders swaps well enough to act on.** Estimates run from −4 to +6 points. Swaps that put an original
  card back in a planted card's place average +3.8, +3.2 and +1.0 points in the three lists that were offered any;
  swaps that touch no planted card average +1.4, +1.0 and 0.0. All four repaired lists beat their damaged versions
  on seeds the screening never saw.
- **Effects add up.** Fitted without one version, the model predicts that version's score to within 0.9 to 1.4
  points, about the noise in one version's score. The sum of the applied estimates predicted the confirmed gain in
  three lists and overshot in Machina Control, where both applied swaps cut the same card.
- **Repair is not restoration.** Only 3 of the 11 applied swaps put an original card back where a planted one sat.
  The screen often preferred to cut a card the original list plays: Book of Moon in Blackwing, Trap Stun in Gladiator
  Beast, Dust Tornado in Machina Control. The repaired Blackwing and Gladiator Beast lists still hold one and three
  planted cards and beat their undamaged originals. That is a statement about this pilot: the network gets little
  from those cards. It is not advice to a person.
- **When the proposer misses, play cannot make up for it.** For Machina Control the proposer named the right cards to
  add and never offered a planted card to cut. It ranked whole swaps by the sum of a cut's and an add's score, so
  Dust Tornado, at two copies where the neighbours play few, took 10 of the 16 places. Ranked on their own, the
  three planted cards are among the six highest cuts in all four lists.
- **The saving in games was modest.** Measuring 16 swaps one at a time to the same precision would take about one
  and a half times as many games. Versions carried under three swaps each, so most games said nothing about most
  swaps.
- **A swap's value splits into its cut and its add.** A model with one value per card cut and one per card added (9
  to 13 values in place of 16) predicts a left-out version as well as the per-swap model in three lists (1.2, 1.0 and
  0.9 points against 1.4, 1.0 and 0.9) and a little worse in Machina Control (1.3 against 1.1). Cuts and adds can
  therefore be screened as separate factors, many to a version.

This is four lists on development seeds, with one kind of damage. The two lists that beat their originals do so in
the network's hands against the network.

### One round with cuts and adds as separate factors

The second form acts on the screening study's faults. For eight known-card-damaged lists, fixed before any result
and including the four above, the proposer names eight cards to cut and eight known cards to add, each ranked on its
own. Each of 48 versions cuts two to four of the proposed cuts and adds as many of the proposed adds. Games per list
are the same as before, 32,256, so 64 possible swaps are covered where 16 were. 258,048 games, none void. The best
cut is paired with the best add, the second with the second, up to four pairs, while a pair's estimate is more than
twice its standard error. The repaired lists were scored as before, on seeds no screening used.

| List | Undamaged | Damaged | Repaired | Repaired − damaged | Repaired − undamaged | Sum of the applied estimates |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Blackwing | 44.4% | 40.5% | 51.7% | +11.2 (8.4 to 14.0) | +7.2 (4.5 to 10.0) | +9.8 |
| Blackwing (second list) | 52.4% | 50.2% | 59.9% | +9.7 (6.9 to 12.8) | +7.5 (4.5 to 10.7) | +9.7 |
| Diva Hero Beat | 65.8% | 54.4% | 65.5% | +11.1 (8.1 to 14.1) | −0.3 (−2.9 to 2.3) | +12.4 |
| Frog Monarch | 48.5% | 43.8% | 50.2% | +6.5 (3.7 to 9.1) | +1.7 (−1.7 to 5.0) | +8.0 |
| Gladiator Beast | 31.4% | 28.7% | 37.3% | +8.6 (5.8 to 11.6) | +5.9 (2.7 to 8.8) | +12.2 |
| Hero Frog | 56.5% | 48.5% | 57.7% | +9.2 (5.8 to 12.6) | +1.3 (−1.8 to 4.5) | +14.8 |
| Machina Control | 69.3% | 57.9% | 68.0% | +10.0 (7.1 to 12.9) | −1.4 (−3.9 to 1.3) | +13.6 |
| Vayu Turbo | 52.4% | 49.3% | 57.0% | +7.7 (4.7 to 10.8) | +4.7 (1.2 to 8.1) | +8.8 |
| Mean | | | | +9.3 (8.2 to 10.3) | +3.3 (1.1 to 5.5) | +11.2 |

- **Every list was repaired in one round.** The damage cost 5.9 points on average and the round won back 9.3. Four
  repaired lists beat their undamaged originals with a range above zero, and the other four are level with theirs.
- **The proposer no longer misses.** All 24 planted cards were among the proposed cuts, and 20 of the 23 cards they
  had replaced were among the proposed adds. Machina Control, which the first form left 7.4 points short, came back
  to within 1.4.
- **Play ranks the planted cards high, not first.** Thirteen of the 24 planted cards were among their list's three
  best cuts, where chance gives nine, and 13 of the 23 applied cuts were planted cards. A planted card's cut is worth
  1.4 points on average against −0.1 for the other proposed cuts. The rest of the gain came from cutting cards the
  original list plays and the network uses badly, and from adds the original does not play, Gorz the Emissary of
  Darkness and Raiza the Storm Monarch most often.
- **Estimates overstate the gain by about a fifth** (11.2 predicted, 9.3 confirmed), as picking the best of noisy
  estimates must. Hero Frog overshot most, 14.8 against 9.2.
- **Additivity strains as versions change more cards.** A left-out version is predicted to within 1.2 to 2.2 points,
  against 0.9 to 1.4 when versions changed under three cards. A swap's standard error stayed at 0.8 points, so this
  form buys four times the coverage for the same games, not more precision.

Eight lists, one kind of damage, development seeds. The confirmation seeds have now been read twice for four of the
lists; the changes between the two forms came from the screening games, not from those seeds. The exit test uses
seeds nothing has read.

One fault found afterwards: Frog Monarch and Vayu Turbo hold Foolish Burial under an alternate-artwork id that most
placed lists do not use, so the proposer took the card for over-played and offered it as a cut in both. In Vayu Turbo
that cut was one of the three applied. The measured results stand as played. The proposer now counts an artwork id
as the card it pictures; production's legality check caught the same fault from the other side, refusing a version
that would have held two copies of that Limited card.

### The same round from undamaged and vanilla-damaged lists

The same eight lists, the same games per list, and the revised proposer: artwork ids counted as one card, and a
card's second copy allowed as a proposal of its own. 258,048 screening games for each start, none void.

**From the undamaged lists**, where nothing is planted and the question is whether a round finds anything better:

| List | Known list | After one round | Change | Sum of the applied estimates | Pairs applied |
| --- | ---: | ---: | --- | ---: | ---: |
| Blackwing | 44.4% | 52.2% | +7.7 (5.2 to 10.4) | +7.2 | 2 |
| Blackwing (second list) | 52.4% | 59.1% | +6.8 (4.3 to 9.3) | +6.5 | 2 |
| Diva Hero Beat | 65.8% | 70.8% | +5.1 (2.4 to 7.6) | +7.5 | 3 |
| Frog Monarch | 48.5% | 55.2% | +6.7 (3.7 to 9.5) | +7.8 | 2 |
| Gladiator Beast | 31.4% | 39.2% | +7.7 (4.7 to 10.8) | +9.6 | 3 |
| Hero Frog | 56.5% | 60.1% | +3.7 (1.7 to 5.7) | +4.7 | 1 |
| Machina Control | 69.3% | 72.5% | +3.2 (0.9 to 5.4) | +8.5 | 2 |
| Vayu Turbo | 52.4% | 61.4% | +9.0 (6.2 to 11.9) | +8.9 | 3 |
| Mean | | | +6.2 (4.9 to 7.5) | +7.6 | |

**From the vanilla-damaged lists** (three copies replaced by Soitsu and Mokey Mokey):

| List | Undamaged | Damaged | Repaired | Repaired − damaged | Repaired − undamaged | Sum of the applied estimates |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Blackwing | 44.4% | 42.1% | 52.1% | +10.0 (6.9 to 13.2) | +7.6 (4.4 to 10.8) | +15.2 |
| Blackwing (second list) | 52.4% | 52.0% | 57.9% | +5.9 (3.2 to 8.8) | +5.6 (2.8 to 8.3) | +10.4 |
| Diva Hero Beat | 65.8% | 56.4% | 64.0% | +7.6 (4.8 to 10.6) | −1.8 (−4.4 to 0.8) | +13.1 |
| Frog Monarch | 48.5% | 38.8% | 48.5% | +9.7 (6.2 to 13.0) | 0.0 (−3.4 to 3.4) | +13.1 |
| Gladiator Beast | 31.4% | 24.7% | 36.6% | +11.9 (9.4 to 14.5) | +5.2 (2.1 to 8.2) | +12.0 |
| Hero Frog | 56.5% | 49.8% | 60.5% | +10.7 (7.2 to 14.2) | +4.1 (0.5 to 7.5) | +10.9 |
| Machina Control | 69.3% | 60.0% | 66.1% | +6.0 (3.3 to 9.0) | −3.3 (−6.2 to −0.4) | +8.2 |
| Vayu Turbo | 52.4% | 46.8% | 59.1% | +12.3 (9.1 to 15.5) | +6.8 (3.8 to 9.7) | +13.4 |
| Mean | | | | +9.3 (7.7 to 10.9) | +3.0 (0.2 to 5.6) | +12.1 |

- **One round improved every known list in the network's hands**, by 3.2 to 9.0 points, each with a range above
  zero on seeds no screening used.
- **What it changed is the pilot's taste.** The cuts are mostly cards that ask for timing or a read of the
  opponent: Book of Moon, Dust Tornado, Trap Stun, Compulsory Evacuation Device, Spiritual Water Art - Aoi. The adds
  are mostly cards that work unaided: Gorz the Emissary of Darkness, Raiza the Storm Monarch, D.D. Warrior Lady,
  more of the archetype's own monsters. In Blackwing, cutting a Book of Moon screened as worth more than cutting a
  vanilla monster (+3.5 and +2.8 for the two copies against +2.2, +1.7 and +1.4), within noise of one another. The
  network gets about as much from that card as from a blank. That is a finding about the play engine as much as
  about decks.
- **Vanilla damage is repaired like known-card damage.** All 24 vanilla copies were proposed as cuts and 19 of the
  28 applied cuts were vanillas. Machina Control is the one list left short of its original, by 3.3 points: the
  margin stopped it at two pairs, and its three Machina monsters want three.
- **Estimates overstate, as before**: by about a fifth from undamaged lists (7.6 predicted, 6.2 confirmed) and a
  quarter from vanilla damage (12.1 against 9.3).

The "beat" half of the exit is therefore easy to meet as written. What it shows depends on whether the gain is the
deck's or the pilot's, which the next study measures.

### Do the built lists' gains hold for other pilots?

The eight lists built from undamaged known lists were chosen and confirmed with the retrained networks. Each built
list and its original were then played against every training list in both seats with two pilots that took no part:
M1's networks, and the scripted heuristic, each on both sides. 1,008 games a list and pilot on new seeds, none void.

| List | Retrained networks (built with) | M1's networks | Heuristic |
| --- | --- | --- | --- |
| Blackwing | +7.7 (5.2 to 10.4) | +6.2 (4.5 to 8.0) | +8.1 (6.2 to 10.1) |
| Blackwing (second list) | +6.8 (4.3 to 9.3) | +6.9 (4.7 to 9.2) | +3.7 (2.3 to 5.1) |
| Diva Hero Beat | +5.1 (2.4 to 7.6) | +8.1 (5.7 to 10.7) | +3.5 (1.3 to 5.9) |
| Frog Monarch | +6.7 (3.7 to 9.5) | +3.7 (0.7 to 6.6) | +6.9 (4.8 to 9.0) |
| Gladiator Beast | +7.7 (4.7 to 10.8) | +5.9 (3.3 to 8.5) | +5.1 (3.1 to 6.9) |
| Hero Frog | +3.7 (1.7 to 5.7) | +4.6 (2.7 to 6.5) | +2.8 (1.4 to 4.3) |
| Machina Control | +3.2 (0.9 to 5.4) | +3.1 (0.9 to 5.4) | +3.2 (1.8 to 4.6) |
| Vayu Turbo | +9.0 (6.2 to 11.9) | +8.3 (4.6 to 12.0) | +6.6 (4.4 to 8.8) |
| Mean | +6.2 (4.9 to 7.5) | +5.9 (4.6 to 7.1) | +5.0 (3.7 to 6.4) |

- **The gains hold.** Every built list beats its original with both other pilots, each with a range above zero.
  M1's networks keep nearly all of the gain and the heuristic about four fifths.
- **So the gain is not one network's habit.** M1's networks were trained the same way on the same lists and could
  share the retrained networks' habits. The heuristic shares nothing with them but the game.
- **It is still a gain for weak pilots.** All three play far below a good human, and the cards cut are ones a good
  human uses well. The built lists are better for players who cannot use a Book of Moon; nothing here says they are
  better lists.

### Does a second round add anything?

The builder proper, `builder.py`, repeats the round: propose, screen, pick, then confirm the picked candidate
against the current list on seeds the screening did not use, and keep it only if the whole 95% range of its gain is
above zero. A list whose round picks nothing, or whose candidate is not kept, is finished. Its first study started
from the eight lists the known-card round had repaired, so this is their second round. 258,048 screening games and
14,112 confirmation games, none void. An independent review of the code found three defects, fixed while this
round's screening played and before its pick. None touched this round's games; the worst would have had a later
round screen on seeds an earlier round confirmed on.

| List | Changes picked | Current | Candidate | Confirmed gain | Sum of estimates | Kept |
| --- | --- | ---: | ---: | --- | ---: | --- |
| Blackwing | Solemn Judgment → Dimensional Prison; Shire, Lightsworn Spirit (planted) → Gorz; Book of Moon → Dimensional Prison | 50.3% | 56.3% | +5.9 (3.4 to 8.2) | +10.5 | yes |
| Blackwing (second list) | none cleared the margin | | | | | finished |
| Diva Hero Beat | Heavy Storm → Deep Sea Diva; Gladiator Beast Murmillo (planted) → Dimensional Prison; Phoenix Wing Wind Blast → E - Emergency Call | 63.1% | 68.9% | +5.8 (2.6 to 9.2) | +8.4 | yes |
| Frog Monarch | Salvage → Junk Synchron | 52.4% | 54.3% | +1.9 (0.0 to 3.8) | +2.8 | no |
| Gladiator Beast | Shrink → Gladiator Beast Darius; Starlight Road → Gladiator Beast Retiari | 37.6% | 40.4% | +2.8 (−0.2 to 5.7) | +5.1 | no |
| Hero Frog | Raigeki Break → Elemental HERO Ocean | 59.4% | 61.6% | +2.2 (0.0 to 4.5) | +3.3 | yes, see below |
| Machina Control | Reckless Greed (planted) → D.D. Warrior Lady | 65.9% | 70.4% | +4.6 (2.6 to 6.6) | +2.1 | yes |
| Vayu Turbo | Solemn Judgment → Lyla, Lightsworn Sorceress; Vortex Trooper (planted) → Caius the Shadow Monarch | 59.4% | 61.6% | +2.2 (−1.2 to 5.6) | +4.4 | no |

- **A second round adds about a third of what the first did.** Seven lists had a candidate and their confirmed
  gains average +3.6 points (2.5 to 4.9), or +3.2 over all eight with the eighth counted as zero, against +9.3 in
  the first round. Three are clear gains of 4.6 to 5.9
  points. The other four are gains of 1.9 to 2.8 that 1,008 games a list cannot tell from zero.
- **Estimates overstate more as gains shrink.** Confirmed gains were about two thirds of the screened estimates
  (3.6 against 5.2), where the first round's were five sixths.
- **Play is done with the planted cards.** Eleven of the 24 were still in the lists and the proposer offered all
  eleven as cuts again. Four were picked. Cutting any of the other seven for the average proposed add screened at
  −0.7 to −0.2 points: the network does as well with Dark Grepher or Breaker the Magical Warrior as with what the
  proposer would put in their place. Three of the four picked cuts were in kept lists, so 16 of the 24 planted
  cards are gone after two rounds.
- **The other cuts are the same kind as before:** Solemn Judgment twice, Heavy Storm, Book of Moon, Phoenix Wing
  Wind Blast, Raigeki Break. These are cards that reward timing or cost a card to use, and the adds are again
  Dimensional Prison, Gorz and monsters.
- **The keep rule was decided by rounding noise for two lists.** Frog Monarch and Hero Frog each had a range whose
  lower end is zero exactly. The code compared it with zero unrounded, and floating-point residue kept Hero Frog
  (4e-18) and refused Frog Monarch (−1e-17). The bound is now rounded first, which refuses both. This round's record
  stands as played, so Hero Frog went on to a further round it should not have had.
- **Confirmation is too short for second-round gains.** The paired standard error of a confirmed gain at 1,008
  games a list is 1.0 to 1.7 points, so a real gain of 2 points is refused more often than kept. Confirmation costs
  a sixteenth of a round's screening; the exit protocol should play three times as many confirmation games.

**A third round** ran on the four kept lists: 129,024 screening and 6,048 confirmation games, none void.

| List | Changes picked | Current | Candidate | Confirmed gain | Kept |
| --- | --- | ---: | ---: | --- | --- |
| Blackwing | Book of Moon → Dimensional Prison | 60.2% | 63.1% | +2.9 (0.8 to 5.1) | yes |
| Diva Hero Beat | none cleared the margin | | | | finished |
| Hero Frog | Spiritual Water Art - Aoi → Raiza the Storm Monarch | 60.5% | 63.8% | +3.3 (1.2 to 5.4) | yes |
| Machina Control | Dust Tornado → Pot of Avarice; Compulsory Evacuation Device → Legacy of Yata-Garasu | 71.3% | 73.2% | +1.9 (−0.5 to 4.2) | no |

A third round is worth about 3 points to half the lists that reach it, one swap at a time. Hero Frog, kept in the
second round by rounding noise, gained again, so its second-round gain was probably real. Two of the eight lists
were still improving when the study stopped here, so the builder does not run out of changes quickly and needs a cap
on rounds. The exit protocol caps at two: the first two rounds carry most of the gain, and a third would add about
five hours for about a point averaged over all builds.

The kept lists were not replayed against their undamaged originals on shared seeds, so this study gives no later-
round figure for that comparison. Development seeds, and the same eight lists as before.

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
5. **Search.** Proposals come from the nearest placed lists, with held-card win rates as a second opinion on what
   to cut. Play then screens them and confirms the winners:
   - *Propose cuts and adds separately.* A short list of cards to cut and a short list of cards to add, each ranked
     on its own, so that one over-played card cannot crowd out the rest.
   - *Screen them as separate factors.* Each version of the list cuts a random set of the proposed cuts and adds an
     equal number of the proposed adds; the score is regressed on which cuts and adds each version carried. One round
     of this repaired all eight lists it was tried on.
   - *Confirm* the changes that screen well against the current list on seeds the screening did not use. The sum of
     screened estimates overstates a gain by about a fifth, so the confirmed figure is the one reported.
   - *Repeat* from the confirmed list while a round still confirms a gain. A second round from repaired lists added
     about a third of the first round's gain, clear for three of the eight lists, and a third round about 3 points
     for two of the four lists that reached it. Rounds are capped.
6. **Transfer.** A built list's gain is also measured with a pilot that took no part in building it: M1's networks,
   and the heuristic. A gain that vanishes there is the pilot's habit, not the deck's strength, and is reported as
   such. For the eight lists built so far the gains held with both.
7. **Exit test,** fixed in [a protocol](edison-m4-protocol.md) before its games and since played:
   - *Recover:* the builder is handed damaged versions of known lists and a fixed budget; its output must score
     close to the undamaged list on fresh seeds. The proposer is denied the original and every list near it, and
     the result with the whole archetype denied is reported beside it.
   - *Beat:* started from undamaged lists, its output must not be worse on fresh seeds, and the number that improve
     with a range above zero is reported.
   - *Legal:* every output passes production's deck check. That check refused a deck with 40 copies of one card and
     a 30-card deck, and passed all 84 damaged lists.

## The exit test: met, November 26, 2026

**`M4_EXIT_MET`, on all four lines of the [frozen protocol](edison-m4-protocol.md).** The builder was handed 13
training lists no study had touched, each once with three planted cards and once as published, and stopped after at
most two rounds. Then each list's original **O**, damaged version **D**, list built from the damaged version **R** and
list built from the original **U** played 3,024 games on seeds nothing had read. Pilot: the retrained Stage B
networks on both sides. These are win rates between weak pilots, and say nothing about human play.

| Line | Rule | Result | |
| --- | --- | --- | --- |
| Repairs | range of mean R − D wholly above zero | +10.0 points (7.0 to 13.0) | met |
| Recovers | lower end of mean R − O above −2.0 | +6.5 points (4.4 to 8.5) | met |
| Does no harm | lower end of mean U − O above −1.0, and at most one list below its original | +7.0 points (5.2 to 8.8); no list below | met |
| Legal | every deck passes production's deck check | 2,674 decks checked, none refused | met |

Means are over the 13 lists, with ranges by Student's t. No cell was void and none was replayed: 2,215,584 games in
all. The run was stopped and resumed twice at the owner's request and played 70 minutes on 4 workers; a cell's
seeds do not depend on the worker count, and the 19 cells in flight at a stop were replayed on their own seeds. The report is
[`m4-exit.json`](../tests/edison/reports/m4-exit/m4-exit.json), and the built lists are beside it.

| List | O | D | R | U | R − D | R − O | U − O |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| `frog_monarch` | 55.0 | 46.9 | 57.6 | 59.0 | +10.8 (9.0 to 12.6) | +2.6 (0.6 to 4.7) | +4.0 (2.2 to 5.9) |
| `g_diva_frog` | 40.6 | 38.8 | 50.4 | 51.1 | +11.5 (9.4 to 13.6) | +9.7 (7.5 to 11.8) | +10.4 (8.8 to 12.2) |
| `g_diva_hero` | 40.9 | 40.4 | 47.1 | 46.0 | +6.7 (4.8 to 8.6) | +6.2 (3.6 to 8.8) | +5.1 (3.2 to 7.0) |
| `g_dragon_turbo` | 35.7 | 36.3 | 38.8 | 40.7 | +2.5 (1.4 to 3.5) | +3.1 (1.5 to 4.8) | +5.0 (3.3 to 6.6) |
| `g_frog_otk` | 29.4 | 28.4 | 38.6 | 36.1 | +10.2 (8.2 to 12.2) | +9.2 (7.4 to 10.8) | +6.8 (5.4 to 8.0) |
| `g_gigavise` | 47.3 | 43.5 | 50.5 | 54.0 | +7.0 (4.8 to 9.1) | +3.2 (1.3 to 5.1) | +6.7 (4.9 to 8.5) |
| `g_hero_beat` | 61.1 | 60.5 | 65.0 | 65.5 | +4.5 (2.2 to 6.9) | +4.0 (1.9 to 5.9) | +4.4 (2.7 to 6.2) |
| `g_lightsworn` | 58.4 | 50.7 | 59.1 | 62.5 | +8.4 (6.6 to 10.4) | +0.7 (−0.9 to 2.4) | +4.2 (2.5 to 5.8) |
| `g_lightsworn_fairy` | 54.8 | 48.4 | 64.4 | 63.4 | +16.0 (13.8 to 18.1) | +9.6 (7.5 to 11.5) | +8.5 (6.5 to 10.5) |
| `g_quickdraw_plant` | 51.0 | 45.1 | 60.4 | 59.7 | +15.3 (13.6 to 17.3) | +9.4 (7.0 to 11.8) | +8.7 (6.6 to 10.7) |
| `g_vayu_turbo_ddev08` | 54.6 | 44.9 | 63.1 | 66.8 | +18.2 (15.7 to 20.7) | +8.5 (5.9 to 10.9) | +12.2 (9.7 to 14.6) |
| `g_zombie_teledad` | 43.9 | 40.5 | 55.3 | 55.6 | +14.8 (13.0 to 16.6) | +11.4 (9.5 to 13.4) | +11.7 (9.4 to 13.9) |
| `machina_gadget` | 57.1 | 59.0 | 63.4 | 60.7 | +4.4 (3.1 to 5.7) | +6.3 (4.4 to 8.1) | +3.5 (1.8 to 5.3) |

Scores in percent, differences in points, each list's range from resampling its 42 cells. R beats D for all 13
lists, R beats O for 12 with `g_lightsworn` level, and U beats O for all 13.

### Readings, not part of the verdict

- **The builder did more than repair, and the damage was mild.** Three planted cards cost 3.6 points on average
  (1.3 to 5.8), and the builder gained 10.0 from the damaged lists. For five lists the damage did not clearly hurt,
  and `machina_gadget` scored 1.8 points higher damaged (0.0 to 3.7). Two of those draws took Heavy Storm out,
  a card these networks use badly. Most of what line 1 measures is the builder improving a list for this pilot,
  which the Undamaged arm shows directly.
- **It did not find every planted card.** Of 39 planted cards the proposer offered 36 as cuts, screening picked 24,
  and 22 are gone from the built lists; 17 remain. Three lists lost all three, and `machina_gadget` kept all three.
  The built lists still beat their originals because other swaps gained more than the remaining planted cards cost.
  R ends 4.1 Main Deck cards from its original on average, U 2.9.
- **Screened estimates overstate, confirmation does not.** Over the rounds that were kept, the screened estimates
  sum to 12.3 points a list in the Recover arm, confirmation said 9.9 and the final evaluation 10.0; in the Undamaged
  arm 9.1, 6.9 and 7.0. Tripling the confirmation games did what it was for.
- **Two rounds do not exhaust it.** Every one of the 26 first rounds was kept. Of the 26 second rounds, 24 picked a
  change and 19 were kept, worth 3.6 points each in the Recover arm and 2.6 in the Undamaged arm. Those 19 builds
  were stopped by the cap while still improving.
- **The changes are again reactive cards out, bodies in.** In the Undamaged arm, where no cut is a planted card, the
  commonest cuts were Dust Tornado (3 lists), then Trap Dustshoot, Solemn Judgment, Book of Moon and Call of the
  Haunted (2 lists each). The commonest adds were Gorz the Emissary of Darkness (5 lists) and Caius the Shadow
  Monarch (3). Across both arms Gorz went into 12 of the 26 builds, and 9 copies of Caius were added. A good player
  would not make several of these cuts; the pilot does not get from those cards what a person does.
- **Transfer: the gains hold for pilots that took no part.** At 1,008 games a deck and pilot, with M1's networks on
  both sides R − O is +5.6 points (2.3 to 8.8) and U − O +6.0 (3.8 to 8.3). With the heuristic on both sides R − O is
  +5.6 (3.4 to 7.7) and U − O +4.8 (2.8 to 6.8). No list is below its original with a range under zero for either
  pilot. All three pilots are weak in the same direction, so this does not show the lists are better for a person.
- **Archetype denied, no games.** As tested, the first-round proposer offered 35 of the 39 planted cards as cuts and
  25 of the 39 replaced cards as adds. With every placed list of the list's own archetype denied it would offer 24
  and 16, and for `g_dragon_turbo`, `g_gigavise` and `machina_gadget` none of the planted cards. The builder leans
  on people's lists of the same archetype; how much it would recover without them was not played.

### Independent recount

Two recounts read the final journal with code that shares nothing with the runner: one by the lead, one by a
Sonnet subagent that was not shown the runner or the report. Both reproduce all four arm means and their ranges to
four places, every list's four scores and differences, and lines 1 to 3. Each list's resampled range moves in the
fourth place with the random draw, which changes one count: the subagent's range for `machina_gadget` damaged against
original starts just below zero where the report's starts just above. No verdict line is near its bar.

The recounts also confirm 6,552 results of 24 games each, all passing, no key twice, seeds 90700000 to 90706551, and
one set of 24 seeds for every deck, seat and network of a pairing. The lead's recount further checked that the ten
journals of the test use ten separate seed ranges inside the declared blocks, and that every built list is its start
with the kept cuts out and the kept adds in.

The subagent asked whether a 7-point gain from undamaged lists could come from the builder having met the same
opponents and networks in building. It did meet them: the score is defined against this field with these networks,
as the protocol says, and fresh seeds guard only against keeping a lucky draw. The transfer reading is the check
on the pilot. A different field was not tested.

### What the exit does and does not show

Stage 1 of the builder works as designed on lists it had not seen: it repairs, it does not harm, it writes legal
decks, and its gains survive fresh seeds and two other pilots. It does not show that the built lists are better
decks. The builder optimises for its pilot, and this pilot undervalues cards that need timing. A stronger pilot is
the lever, not more builder rounds. It also covers only the 225 cards the networks know; cards outside them are
stage 2 and need a wider pilot, which [M5](edison-roadmap.md) needs too.

## What this will not be

- A ranking of decks for people. Scores are in the network's hands against the network.
- A builder that invents. Its proposals come from how people already build an archetype; play prunes and orders them.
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
python tools/edison/deckbuilder/prior_card_counts.py
python tools/edison/deckbuilder/attribution.py run --workers 15
python tools/edison/deckbuilder/attribution.py analyze
python tools/edison/deckbuilder/critic.py run --workers 12
python tools/edison/deckbuilder/critic.py analyze
python tools/edison/deckbuilder/prior_neighbours.py
python tools/edison/deckbuilder/screen.py build
python tools/edison/deckbuilder/screen.py run --workers 15
python tools/edison/deckbuilder/screen.py analyze
python tools/edison/deckbuilder/screen.py confirm --workers 15
python tools/edison/deckbuilder/screen_factors.py build
python tools/edison/deckbuilder/screen_factors.py run --workers 15
python tools/edison/deckbuilder/screen_factors.py analyze
python tools/edison/deckbuilder/screen_factors.py confirm --workers 15
```

The last four again with `--level 0` and with `--level d3` give the sixth study. The seventh:

```
python tools/edison/deckbuilder/transfer.py run --workers 15
python tools/edison/deckbuilder/transfer.py analyze
```

The eighth, where the middle line is one round and is repeated until no list is still being built:

```
python tools/edison/deckbuilder/builder.py dev-k3-second init
for step in build "screen --workers 15" pick "confirm --workers 15"; do python tools/edison/deckbuilder/builder.py dev-k3-second $step; done
python tools/edison/deckbuilder/builder.py dev-k3-second report
```

Sensitivity seeds are 89800000 to 89803527; the held-card study replays them and the screening study's repaired
lists are scored on them. The value study deals from 89820000. Screening seeds are 89830000 to 89831343 for
the first form, 89840000 to 89842687 for the second, 89850000 to 89852687 from vanilla damage and 89860000 to
89862687 from the undamaged lists. The transfer study uses 89870000 to 89879071. The builder study's
first round screens on 89880000 to 89882687 and confirms on 89890000 to 89891343, and its second on 89900000 to
89902351 and 89910000 to 89911175. The study stops there. Large output is in
`/home/mada/ygo-agent/build/edison-m4-2026-11-17/`.
