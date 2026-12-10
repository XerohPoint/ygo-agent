# Edison position loader

**Status: the loader works and passes its acceptance test, and a matcher turns Dueling Book replay logs into loader
scripts (December 8, 2026). On our own games rendered as logs it follows 185 of 240 cleanly (184 on the engine
with the card-rulings fixes); of the archive's 486
first games with both lists published, 88 (18%) as typed and 39 more with four logging habits written out
(December 9; all 486 tried: 128, 26%; with three fixes from the diagnosis of the rest, 174, 36%, and 174 again
on the engine with the card-rulings fixes). Both were
reviewed independently and the findings fixed. The
owner graded the ten positions of one game where the networks differ from the player: all ten are the networks'
mistakes. Over all 88 games the networks' move is the player's in 45% of the player's own moves (28% by chance):
they agree where the player acts and not where the player stops. Knowing 116 more cards moves that by a tenth of a
point, and a search of 512 playouts over every option does not prefer the players' stop either (+0.19 points,
−0.48 to +0.88): search labels will not teach it.**

Until now the network and the search could be asked about a position only if it came from one of our own seeded
games. This closes the gap the [handoff](fable-5.2-handoff-2026-11-12.md) lists as "real external positions": a
position from a game people played can be loaded, shown, and put to the network and the search.

## How a position is loaded

By replaying the game from its opening. A script names the two lists, fixes the opening hands, and then gives each
decision in order; the engine plays it. Every piece of turn state (a Normal Summon already used, a card set this
turn, an effect used once this turn, equips, counters, a chain in progress) is then the engine's own.

Building the board directly was tried in November and [failed](edison-forward-model.md): boards built through the
core's interface offered exactly the right actions 8% of the time, because that state cannot be put in from outside.

A transcript cannot supply two things, and those are the loader's only privileged inputs:

| Script line | What it does |
| --- | --- |
| `decks NAME0 NAME1` | The two lists, by registry name or `.ydk` path. Seat 0 takes the first turn and draws on it |
| `order SEAT CODE...` | The top of that seat's Main Deck at the start, top first: the opening hand and first draws |
| `discard_choice SEAT...` | Before the duel starts: these seats choose their End Phase hand-size discard as an ordinary decision. Without the line the environment discards at random for both seats, as in every game the networks were trained on. Added December 8 for the [play board](edison-play-board.md); in the source, not yet in the built loader binary, which refuses the line |
| `top SEAT CODE...` | The next cards of that seat's Deck, top first, from here on. The rest keep their order |
| `seed N` | Reseeds the random streams, for a shuffle followed by a draw in one step, a coin, a die, a random pick |
| `play INDEX [ROW]` | Takes option INDEX of the pending decision. With ROW the option must be that one, byte for byte |

`top` rearranges the same card objects the way the core's own shuffle does. It refuses whenever something holds the
Deck's order: a pending shuffle, a face-up Deck card, a card a player has been shown in place, a prompt that offers
Deck cards, or an effect in progress that holds a Deck card. A refused line stops the script with its line number
and reason; the transcriber puts the `top` after the next play.

The true duel is kept exactly as the search's referee keeps it, so the search opened on a loaded position is the
search that would have been opened had the game been ours. Nothing on the network's or the search's path reads
hidden cards: the network sees the acting seat's own observation, and the search must deal the opponent's hidden
cards before it can step.

```
nice -n 19 bash tools/edison/position/build.sh
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/position.py show SCRIPT
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/position.py rank SCRIPT --round 7
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/position/position.py find-seed SCRIPT --expect "hand 0 CODE CODE"
```

`show` prints the board in words and the numbered options. `rank` prints each network's probabilities over the
options and the search's ranking. `find-seed` tries seeds before the script's last play until the result matches.

## Acceptance test: a scripted duel must reproduce a natural one

`test_position.py`, 12 minutes at four processes. A natural duel A is played the production way. A scripted duel B
starts from another seed with `order` set to A's starting Decks, and before every play a `top` forces both Decks to
A's order. At every decision the acting seat, the option rows, every byte of the acting seat's observation and every
zone are compared. Where a step's own randomness makes B differ (confirmed by rolling B back, giving it A's random
streams, and seeing it then follow A), a seed is searched for that makes B's step come out as A's, a `seed` line is
written into the script, and the duel goes on. Where none is found the script ends there and the test goes on
without it.

The numbers are from the run of December 8 after the fixes below.

| Games | Played by | Decisions compared | Followed to the end | Unexplained differences |
| --- | --- | ---: | ---: | ---: |
| 2,100, all 21 lists | random legal options | 501,811 | 1,947 | 0 |
| 630 | the three round-7 networks | 82,124 | 580 | 0 |
| 420, compared by card id | random | 103,012 | 409 | 0 |
| 420, same seed (control) | random | 104,851 | 420, identical to the last byte | 0 |
| 420, `top` disabled (must fail) | random | 30,948 | 35 | 385 games stop on an unforced Deck |

- **Random events needing a reseed, random play:** 9,536 in 2,100 games: a Deck shuffled and used inside one step
  4,796, a coin, die or random pick 2,510, a hand shuffle 2,204, the End Phase discard 26. A seed was found and
  written as a script line 4,563 times. 1,085 scripts end at a random step no seed was found for, most often a
  shuffle followed by a draw.
- **Games that stop early: copy identity.** 109 of the 2,100 and 44 of the 630. A transcript names cards, not
  copies, and two copies of a card can differ in ways nobody sees: one that has been in the hand and gone back is
  marked differently from one that never left the Deck, and the engine lists same-name options in object order. The
  test, which demands byte equality with one particular natural duel, stops there. For a real transcript there is no
  such twin to equal: either copy gives a legal game. A stop is in this class only if the two duels hold the same
  card names in every place, the same life points and positions, and the same pending decision with its options in
  another order at most.
- **Games that stop early: copy numbering.** 37 of the 2,100 and 4 of the 630. Here something visible differs at
  the stop: another card picked at random, a different card summoned. The cause is still which copy sat where: the
  engine orders a group of cards by its internal card numbers, so a random pick or "the first of the group" lands
  on another card. Each is proved by replay: B rolled back up to eight steps and given A's card numbering and A's
  random streams then follows A. Among them: Power Tool Dragon's random pick of three Equip Spells, Thestalos
  discarding at random, Return from the Different Dimension summoning in card-number order, and a position prompt
  for another card two steps after such a pick.
- **Games that stop early: `top` refused.** 7 of 2,100 and 2 of 630, where a legitimate refusal left an order
  unforced. `top` now also refuses to move a card whose place in the Deck is known because it was put there since
  the last shuffle; that fired in 6 games.
- **Replay.** All 2,100 scripts, run again by `show` in a fresh process, reproduce the scripted duel's state,
  including 4,563 `seed` lines after the start in 1,479 of them.
- **The search.** On a natural position, `edison_position rank` and the pinned `edison_search rank` give the same
  option rows, network outputs and search estimates, exactly.

The network games are fewer and shorter than the random ones, and the test is on our own lists. It shows the loader
reproduces engine games. It does not show that human games can be transcribed; that is the next section's work.

### What an independent review found (December 8), and what was done

A reviewer who did not write the loader read the binary, the Python side, the tests and the build, and ran its own
snapshot tests. It found no case where a well-formed script leaves the engine somewhere other than where the script
put it. In about 190 snapshots taken mid-chain and mid-selection across 9 games, every restore gave back the full
state exactly and every later step matched a fresh process. `rank` reads only the acting seat's observation.

Fixed the same day, by an engineer other than the reviewer, and the acceptance test run again on the rebuilt
binary (17 stages, all pass). On ten scripts of every outcome the old and new binaries give the same answers line
for line.

- **"0 unexplained" claimed more than the test showed.** A stop was classed as copy identity as soon as any
  physical copy differed, so a real fault that put a wrong card somewhere would have landed there. The class is now
  the strict one above. Every stop that left it, the 11 the reviewer found among them, is in the proved "copy
  numbering" class; none is unexplained. A mutant binary with the old rule fails five of the new checks.
- **The replayed scripts were prefixes** with no `seed` line after the start. They now carry them, as above.
- **`serve` failed open in three ways.** After a void it now refuses everything but a restore or a drop. A number
  too large to parse is a plain refusal. A refused line no longer starts the duel, and `seed` answers whether it
  set the start seed or reseeded.
- **A card code above 2^32 wrapped** to another card. It is refused.
- **Tests that could not fail** now can, and a void, a partial `order` and `top`, `drop` and the `.ydk` path are
  tested. The void is forced by a test hook: no real engine failure could be provoked.
- **`position.py`** writes its shared files atomically and gives two `.ydk` files of one name separate places.

Still open:

- **The hashes leave things out:** the chain, changed ATK and DEF, what an equip is on, counters, whether the
  Normal Summon is used. Two states that differ only in those hash the same.
- **`serve`'s `state` is privileged throughout,** including the card named in each option, which can be an
  opponent's face-down card. Anything shown to a player or a reviewer as "what the actor saw" must not be built
  from it unchecked.
- **The build** pins the certified core but not the worktree's own headers, the Lua library or the script set, and
  two builds of the same source differ in their bytes.
- The seed search fails on about one random step in five, and the script ends there.

## From a human game to a script

`duel_log.py` reads a Dueling Book replay log, in either of the two layouts met so far, into events: draws, summons,
activations, cards moved, attacks, life changes, phases. `import_exports.py` takes a folder of exported matches
(header, published decklists, log) and writes each as a log with the players named A and B, the lists as `.ydk`
files given to the seat whose draws they hold, and a summary.

**What the owner's archive holds** (supplied December 8, 2026: 707 matches from 87 tournaments played between July
2023 and November 2026):

| | |
| --- | ---: |
| Matches read | 703 of 707 (three have no game in the log, one has a third person acting) |
| Log lines read | 541,311; one line not read |
| Games | 1,827, of 20,529 turns and 98,517 logged plays |
| Matches with both lists published | 490 (1,270 games); with one, 207; with neither, 6 |
| Of the 490, game 1 draws only cards on the two main lists | 486 |
| Games after the first, in those 490, where a sided-in card is drawn | 749 of 780 |
| Distinct published lists | 511, every one legal in production |
| Of the 490, the networks know every Main and Extra Deck card of both lists | 134 |
| Of the 490, they know every Side Deck card as well | 1 |

A logged play is a summon, an activation, a declared effect, an attack or a turn ended. It is not an engine
decision: the engine asks more questions than a player clicks.

- **The field is narrow.** Of 1,394 seats, Blackwing and Vayu Turbo are 626, then Hero Frog 127, Gladiator Beast 90,
  Frog Monarch 70, Dragon Turbo 59, Frog OTK 48, Lightsworn 46; 52 deck types in all.
- **The networks' 225 cards are not enough.** The two-list matches hold 188 Main and Extra Deck cards they do not
  know, and 247 counting Side Decks. In the main lists the commonest are Jar of Greed (94 copies), Pyramid Turtle
  (69), Spirit Reaper (67), Waboku (56), My Body as a Shield (54), Gravekeeper's Spy (45), Creature Swap (44) and
  Prime Material Dragon (44). Adding cards in the order that completes the most matches:

  | Cards added | Game 1 fully known, of 490 | Every game fully known, Side Decks included |
  | ---: | ---: | ---: |
  | 0 | 134 | 1 |
  | 20 | 306 | 134 |
  | 40 | 364 | 238 |
  | 80 | 437 | 366 |
  | 120 | 458 | 422 |

  The two columns are separate orders: the cards that complete game 1s are not the cards that complete Side Decks.
  One set of 80 chosen for both reaches 391 and 361. It is the [wider pilot](edison-wide-pilot.md)'s choice.
- **Side decks are used in nearly every later game,** and the log shows what came in, never what went out. Only
  game 1 has both lists exact.

None of this says how many of these games the engine will follow. That is the matcher's result, below.

A log is not a game record. Dueling Book has no rules engine, so the log is what the players did with the cards by
hand: no line for a prompt declined, costs and effects as separate clicks in any order, life points typed in,
misclicks and corrections.

### The matcher

`match_log.py` replays the log's own card movements to know the expected table after every event, then searches the
engine's options at each decision, depth first with snapshots, for a path that keeps the engine on that track.
Nothing is forced: the engine only ever takes legal options.

- **Attacks and life points bind the path.** The engine may not pass an attack line without declaring that attack,
  nor a life point line without its own life points equal to the log's running total there or within eight lines.
  An earlier version used life points only to break ties and "followed" games in which attacks never happened: it
  ended game 1 of the IMNCS06 final with the loser on 7100 where the log has 1700.
- **Battle positions bind too**, wherever the log states them, and so do the log's last lines: the attacks and life
  point totals after its last card change, and the win.
- **Four outcomes.** *Followed, life points equal throughout*: the only class used for anything. *Followed with a
  life-point gap*: the search could not meet the log's totals from some line on. *Followed to the last card
  change, the log's last lines not met.* *Not followed*: the event reached and the cause are reported.
- **Each decision says how the log establishes it.** `line`: the log has a line for this very choice. `result`: the
  first later line naming any of the decision's cards names the chosen one. `only_follows`: no other option keeps
  the engine on the log. `none`: the log does not say, and the matcher's pick is only a pick. At a chain or yes/no
  prompt the matcher declines unless declining cannot follow the log, since a log does not say at which of several
  prompts in a row a card was activated. Nothing downstream may call a `none` decision "what the player chose".
- **Replay check.** A followed game's script is run again by `show` in a fresh process and must end on the same
  table.

**On our own games** (`test_match_log.py`: 240 engine duels rendered as logs, so the truth is known; 32 minutes at
four processes). The test now passes or fails on three rules: decisions the log establishes must be the original
duel's choice, no clean game may end in other cards, life points or battle positions than the original, and at
least 180 games must be clean.

| | Games |
| --- | ---: |
| Followed, life points equal throughout | 184 |
| Followed with a life-point gap | 1 |
| Followed to the last card change, last 2 or 3 lines not met | 3 |
| Not followed (51 at the search budget) | 52 |

- Of 15,425 established decisions that line up with the original duel, 15,395 are its choice or an equivalent one
  (99.8%). Of the 30 others, 9 are tokens of one name with different codes and 5 are a summon the test's log
  writer does not print. Decisions marked `none` differ from the original in 824 of 2,566: that is the class the
  first version silently presented as the player's choice.
- With 30% of the "declared effect" lines dropped from the logs, as people's logs lack them: 184 clean again, and
  99.75% of established decisions equal (the engineer's run; not repeated after the last small change).
- The rendered logs have none of a person's other habits (clicks out of order, typed totals), so this is an upper
  bound on what real logs give.

**On the 16 games of the IMNCS06 top 8** (the development set): 5 followed with life points equal throughout, all
passing the replay check; 1 followed to its last card change with its last line not met (the log ends on a direct
attack declared and then a concession, which the engine cannot reproduce without dealing the damage); 10 not
followed, 9 of them at the search budget. Where the cause was traced it is usually the log, not the engine: a
second "direct attack" typed in one Battle Phase, an effect resolved with no activation line, costs clicked out of
order.

**On the archive** (`match_batch.py`: the first games of the 486 two-list matches whose game 1 shows only cards on
the main lists, 100,000 engine steps a search pass), with the fixed matcher:

| | Games |
| --- | ---: |
| Followed, life points equal throughout | 88 (18%) |
| Followed to the last card change, the log's last lines not met | 13 |
| Followed with a life-point gap | 1 |
| Not followed: the search budget ran out | 358 |
| Not followed: no option left that fits the log | 26 |
| No result (crash or time-out) | 0 |

- All 88 clean games pass the replay check: the script, played again in a fresh process, ends where the matcher
  did (82 at a decision, 6 at the end of the duel).
- Their 13,044 decisions are established by a log line in 6,670, by the result in 3,997, by what follows alone in
  301, and not at all in 2,076 (16%). Those last are not presented as the player's choice.
- A game not followed gets through half of its turns at the median. The clean games are no shorter than the rest
  (a median of 8.5 turns in the log against 9).
- By pairing, among the commonest: Blackwing against Vayu Turbo 10 clean of 56, Blackwing mirror 7 of 29, Vayu
  Turbo mirror 5 of 24, Blackwing against Hero Frog 6 of 23, Gladiator Beast against Vayu Turbo 9 of 22, Frog
  Monarch against Vayu Turbo 3 of 21.
- The share is the same as in a first run made before the fixes, which was stopped at 198 games with 35 clean
  (18%). The fixes made the decisions honest about their evidence; they did not make more games follow. What
  stops a game is still, where traced, a log that leaves out or reorders something the engine needs.
- The matching took 16 hours of processor time. Totals are in the batch's own `summary.json`, outside the
  repository.

**More budget does not follow more games (December 8).** 48 of the 358 games that stop on the budget, taken by a
fixed rule (the first 48 by the hash of event and match), were matched again with five times the budget
(500,000 engine steps a pass, 10.5 hours of processor time): none followed. 46 ran out of budget again and 2 ran
out of options; 47 stop at the same log line as before and one gets five turns further. The budget is where a
game stops, not why.

Where the 384 unfollowed games stop, by the log line reached (counts of games; the line's shape with the card
taken out):

| Line | Games | Commonest cards |
| --- | ---: | --- |
| Sent a card from the field to the Graveyard | 71 | Phoenix Wing Wind Blast 7, Mind Control 5, Ryko 5 |
| Sent a card from the Deck to the Graveyard | 50 | Treeborn Frog 27, Substitoad 12, Lonefire Blossom 5 |
| Sent a card from the hand to the Graveyard | 48 | Reinforcement of the Army 11, Kalut 11 |
| Activated a Set card | 37 | Bottomless Trap Hole 4, Deck Devastation Virus 4 |
| Special Summoned a card from the Deck | 39 | Elemental HERO Stratos 21, Ryko 4, Gale 4 |
| Drew a card | 24 | no card more than twice |
| Set a card from the hand | 17 | Bottomless Trap Hole 3 |
| Other lines | 98 | |

Two of these look like habits of the people logging rather than of the engine, from the lines around them in a
few games each (not yet traced in the matcher): Elemental HERO Stratos "Special Summoned ... from Deck" straight
after E - Emergency Call or Reinforcement of the Army, as if dragged to the field instead of added to the hand
and Normal Summoned (21 games stop there); and a Spell sent from the hand to the Graveyard with its effect taken
and the card never placed. The matcher now follows such shortcuts with the decisions they imply marked as
inferred: see "Logging habits written out" below.

### Logging habits written out (December 9)

The owner, who knows how these games are logged, named four habits. Dueling Book lets a card be dragged anywhere,
so a player often skips a place the rules send the card through, or types a line late:

| Habit | The line as typed | Read as |
| --- | --- | --- |
| `deck_to_field` | A monster "Special Summoned from Deck" straight after a search (Reinforcement of the Army, E - Emergency Call, Black Whirlwind) | Added to the hand, then Summoned from the hand |
| `spell_from_hand` | A Spell "sent from hand to GY" in its player's own turn | Activated from the hand, then sent to the Graveyard |
| `deck_to_graveyard` | A monster "sent from Deck to GY" (Substitoad tributing what it has just Summoned, Lonefire Blossom) | Special Summoned from the Deck, then sent from the field |
| `hand_effect_in_battle` | Kalut "sent from hand to GY" after a battle of its player's Blackwing, often after the damage is typed | Kalut's effect in that battle's Damage Step, moved back to the attack |
| `trailing_draw` (added later the same day, below) | The player whose turn it is not "Drew" cards just before conceding | Not a play: the conceding player looking at the next cards. Dropped |

`read_shortcuts` writes each such line out as the steps the engine takes. The log as typed is always searched
first; only a game it does not follow gets a second search with the habits written out (`search_game`). A game
played as the line literally says is still followed, because the table after the written-out steps is the table
after the line as typed.

**What a reading may be evidence for.** A step the log only implies is not something the player typed. Every
decision in an action that touches a written-out line is labelled `inferred`, a label outside `review.ESTABLISHED`,
so it never counts in "is the networks' move the player's move". A game that ends on a Kalut reading (the log has
the attack's damage and then a concession) is marked `duel_ended_on_reading`, and is accepted only when the
engine's Life Points before that step are the log's and, where the damage is typed, the damage with Kalut's 1,400
reaches the loser's Life Points.

**Result.** 122 of the 384 unfollowed first games were matched again: the 111 that stop at a line of one of these
shapes, and 11 more taken for the Kalut reading. 39 follow to the end with Life Points equal throughout and replay
to the same result (16 took a `deck_to_field` reading, 17 `deck_to_graveyard`, 10 Kalut, 6 `spell_from_hand`; a
game may take several). 7 of the 39 end on a Kalut reading; in two of those the log types no damage, so the lethal
blow is the engine's word. Over the 39 games: 2,626 decisions rest on a typed line, 1,544 are otherwise
established, 704 are inferred and 1,367 have no evidence. The 88 games that follow as typed are untouched: all 88
follow again and their scripts are byte for byte the earlier ones. On our own games rendered as logs, 185 of 240
follow (184 before), every game in the class it had.

**Independent review, and what was done.** A reviewer read the first version and recounted its games. Three
findings, all fixed before these numbers were taken:

- 25 decisions in the newly followed games were marked established while their evidence was a written-out step
  (an implied Spell activation, picks at a search). Now none is, by the matcher's own mark and by a separate count
  in the test (`established_on_written`, which fails the run above zero). Inferred decisions went from 129 to 704
  because the marking is by whole action and deliberately wide.
- A hand-size discard of a Spell that changes nothing on the table (Shrink, Rush Recklessly), typed with no End
  Phase line, could be read as an activation and give a falsely clean game. A send that is its player's last
  action of the turn is no longer read as an activation, and any phase line ends the Kalut window. No game of the
  39 used either reading.
- The Kalut ending checked no Life Points. It now does, as above.

The fixed run was recounted with separate code: 39 clean with replay equal, the label counts above, no
established decision on a written-out step, 88 of 88 scripts identical, and the unit checks pass with no failure.
The fixes themselves were not read by a second reviewer.

**All 486 tried (December 9, `batch-g1-v3`).** The whole batch was then run with the habits written out, so the
262 games not chosen above were tried too. 128 follow cleanly with replay equal: the 88 as typed (same decision
counts, no reading taken), the same 39, and one more (PBR44/02) that follows on the second search without taking
a reading. So the four habits are spent: the 262 gave one game. 340 are not followed (332 at the budget, 8 with
every path tried), 17 follow to the last card change with the log's last lines unmet, one has a Life Point gap.
The 128 games hold 19,359 decisions (9,342 on a typed line, 5,855 otherwise established, 709 inferred, 3,453 with
no evidence).

The 340 games not followed are followed for part of their length: a median of 60% of the log's turns, 97 of them
for four fifths or more, and their followed parts hold 39,002 decisions, twice the clean games' count. Those
decisions are not usable as they stand, since a path that fails later may have gone wrong earlier, but they are
the largest stock of tournament play in reach. The lines they stop at are of many kinds and no one habit stands
out: a monster sent from the field to the Graveyard (48), an activation (54), another card sent to the Graveyard
(62), a draw (32), a Special Summon (38), a banish (20), a Set (19), a return (19), a move between zones (18).

**Why the 340 stop (December 9, a helper's diagnosis from the logs on disk; no fix is in the matcher yet).**
194 games were given a cause by script, about 40 more by reading, and about 105 are unexplained.

| Cause | Games | Kind |
| --- | ---: | --- |
| "Set" not stripped from "Returned Set X" and "Moved Set X" lines and from the control note | 41 | The log reader's bug |
| An attack line that can only be passed by its own declaration step: after a late clean-up line (28), a flip's yes or no (11), a repeated line after a replay (11) | 50 | The matcher's bug |
| The last activation before the concession never resolves in the log | 24 | The log ends early |
| Goyo Guardian: the log moves the destroyed monster straight across; the engine sends it to the Graveyard and Special Summons it | 17 | Logging habit |
| The other player's draws typed just before the concession | 16 | Logging habit |
| A Token's attack has no code, so it can never match | 14 | The matcher's bug |
| A Life Point line typed wrongly or corrected by hand | 12 | The player's correction |
| A Trap typed late, around a step back to Main Phase 1 | 6 | Take-back, to be confirmed |
| Super Rejuvenation, Super-Nimble Mega Hamster, Wulf typed "from Deck", control changes | 14 | Mixed |
| Read by hand only, a few games each (Royal Oppression, Machina and Jinzo, Reckless Greed, Treeborn Frog and others) | about 43 | Mixed |

A trial with scratch patches for the first, second, fifth and sixth rows and a Goyo rewrite, over 208 of the
games at smaller budgets, followed 54 to the last card change, 46 with every end check met, and took 42 further.
Those figures are a guide: the real fixes are being built with tests and will be counted at the batch's budget.

**Three fixes built, reviewed and counted (December 9, `batch-g1-v5`): 174 clean, 36%.** All 486 games were
matched again at the batch's budget with the fixes below. 174 follow with Life Points equal throughout and
replay to the same result: all 128 of before and 46 more. 287 are not followed (278 at the budget, 9 with every
path tried; a median of 60% of the log's turns followed), 22 follow to the last card change with the log's last
lines unmet, 3 have a Life Point gap. The 174 games come from 66 tournaments and hold 28,345 decisions: 13,392
on a typed line, 8,986 otherwise established, 1,149 inferred, 4,818 with no evidence. The counts are the
batch's own and a separate recount's.

- *"Set" in Returned and Moved lines and in the control note* (the log reader). The prefix is stripped, with a
  fallback to the whole name for a card whose name begins with the word; a Set monster moved between Monster
  Zones stays face-down.
- *A Token's attack* (the matcher). A Token's line names no card code; it now fits an attack option only when
  that option is a Token's. The zone is not bound, so two Tokens of one kind are not told apart.
- *The other player's draws just before a concession* (a fifth reading, `trailing_draw`, taken in 19 clean
  games). Second search only. A change of control stops the walk back through the lines, and nothing is
  dropped in a turn that names a card whose text draws. In that turn, decisions established by a result become
  `inferred`; typed lines keep their label and are flagged.
- *A conceded game the engine ends first.* The review of these fixes found that a game was counted clean when
  the engine ended the duel before the log's concession, with the winner unchecked and the replay check
  comparing nothing. Now the engine's winner must be the player who did not concede, and such games are
  counted apart (`clean_with_the_duel_ended_by_the_engine`): 19 of the 174.

Of the 46 new games, 19 take the trailing-draw reading, 11 are ended by the engine with the right winner, and 21
take neither and follow through the first two fixes alone (a game may be in two of these). 126 of the earlier
128 scripts are byte for byte the same; two differ (BEAK10/09, EWCQ12/12) because a take-back's "Set" line is
now read correctly, and both replay to the same result.

*Review.* A second helper read the first version of the fixes and found six points, the conceded-game gap the
gravest; the batch then running was stopped, all six were fixed, and each new check was shown to fail under
eleven deliberate breaks of the code. The unit checks pass (66, no failure), the log reader's own tests pass,
and our own games rendered as logs follow as before (185 of 240). The second round of fixes was verified by
those breaks and reruns and not read by a second reviewer.

*Left out.* The attack-line fix (the second row of the table, 50 games) could not be shown safe and is not in.
Goyo Guardian's move, Super Rejuvenation's miscounts, the Hamster shown face-up and then Set, the six
take-backs and an activation left unresolved at a concession are not written into the matcher either.

*The engine under this batch is the one before the card-rulings fixes* ([the audit](edison-card-rulings-audit.md)).

**The same batch on the engine with the card-rulings fixes (December 9, `batch-g1-v6`): 174 clean again.** The
position binary was rebuilt on the fixed engine (the old one is kept beside it as
`edison_position-before-rulings-fixes`); the loader's acceptance test, the log reader's test, the matcher's
unit checks and the review tool's test pass on it, and our own games rendered as logs follow cleanly in 184
of 240 (185 before; the floor is 180). All 486 games were then matched again with the same matcher and budget.

| | before the fixes (`v5`) | after (`v6`) |
|---|---|---|
| Followed, Life Points equal throughout, replay equal | 174 | 174 |
| Followed to the last card change, last lines unmet | 22 | 23 |
| Followed with a Life Point gap | 3 | 2 |
| Not followed (budget; options exhausted) | 287 (278; 9) | 287 (278; 9) |
| Decisions in the clean games | 28,345 | 28,457 |
| Clean games ended by the engine with the log's winner | 19 | 19 |

The 174 hold 13,459 decisions established by a line, 8,602 by a result, 540 that only follow, 1,089 inferred
and 4,767 with nothing; they come from 66 tournaments, and by the split of the players design 50 are exam
games, 39 validation and 85 training. Four games changed class, and each was looked at:

- Two follow that did not, both through Royal Oppression as the fixes now have it: one against Archlord
  Kristya's Special Summon from the hand (EWCQ08 match 13, now clean, in 17 seconds where the search had run
  out), one chained to Future Fusion's activation (EGWCQ23 match 07, now to the last card change).
- One clean game ran out of budget in a loop of Ultimate Offering and Swap Frog (SESB14 match 14): the fixed
  Offering is offered again in every chain and the search has more to try. Run alone at five times the budget
  it follows cleanly with an equal replay, so this one is cost.
- One game with a Life Point gap is now not followed (PBR47 match 02). The gap was Royal Oppression's 800
  against a Special Summon from the hand, which the fixed engine plays. Two turns later the search answers
  Treeborn Frog's prompt in the Standby Phase, Royal Oppression negates it for 800, and it does so again and
  again, each 800 fitting a line the log has further on; the log's player declined the Frog there. At five
  times the budget it still stops in that place. It reads as the search's order and not as a rule, but it was
  not followed to the end.

Of the 173 games clean in both runs, 151 have the same script byte for byte and 22 differ, by the prompts the
fixes add or move: Mega Hamster's question is now the plain yes/no at resolution (13 games), a chain window
that was not there (5), a card choice that now ends with "finish" (2), Ultimate Offering taken in a chain (1),
and one game whose decisions are the same and only the script's lines differ.

**The same batch on core revision r7 (December 10, `batch-g1-v7`): nothing moves.** The loader's binary was
rebuilt on the core with Edison's Damage Step sub-steps ([the card rulings audit](edison-card-rulings-audit.md))
and all 486 games matched again: the same four totals, and for each of the 174 clean games the script, the
decisions and the events are byte for byte those of `batch-g1-v6`. The new window is silent where nothing can
be chosen, and no clean game holds a play it changes. One game that was not followed before stops earlier now
(DSENQ02 match 02, turn 2 where it was turn 4): a Koa'ki Meiru Drago attacks, loses to Honest, and its
controller Special Summons Tragoedia while Drago is still on the field. The ruling the new core enforces says
Drago, destroyed by battle, still stops that Summon; the players made it. It is one game on a manual
simulator, and the question is with the owner.

**On core revision r9 (December 10, `batch-g1-v8`): that game follows again.** The owner ruled the Summon
legal and the core marks a battle loser before sub-step 5 again (revision r9, in the card rulings audit). All
486 games matched once more on a binary built on it: the same four totals, and 485 games whose script,
decisions and events are byte for byte those of `batch-g1-v7`, the 174 clean games among them. The one that
moved is DSENQ02 match 02, back to turn 4 with the files it had in `batch-g1-v6`. Against `batch-g1-v6` one
game differs, and did already in `batch-g1-v7`, where the comparison of the games not followed read their
reports only and missed it: in EWCQ13 match 03 a monster attacks a Set Flip monster, takes the damage, and its
controller is asked about Tragoedia with a yes/no prompt where the old core asked in the chain prompt it
shared with the Flip Effect. Battle damage effects have their own window now. The answer and everything after
it are the same; the game is not a clean one, so no row comes from it.

**The owner's answers (December 9).**

- *Super Rejuvenation* counts Dragons discarded by Card Destruction, and only Dragons. By that, the turn in
  PBR56/01 has eight (two by Trade-In, one by Cards of Consonance, five by Card Destruction; a Tragoedia
  discarded with them does not count), and the player drew seven, both times it resolved. So the engine's eight
  is right and the log is the player's count; such a game cannot follow as typed.
- *Royal Oppression* was normally turned face-up and paid for in the window of the Special Summon it negates.
  The Edison rulings (edisonformat.com's card rulings P to R and edisonformat.net's card page, read December 9)
  say the effect can be used the moment the card is activated, that is flipped face-up; that it can be
  activated at the Summon negation timing, as Black Horn of Heaven is; that it can answer a card or effect that
  would Special Summon; and that if the card is flipped without the effect being used, the effect cannot be
  activated later in that same chain.
  Tried in the engine (December 9, `build/edison-rulings-2026-12-09/tests/part2/t01`): chained to an effect
  that Special Summons (One for One), a Set copy offers the flip and the engine then asks whether to use the
  effect now; yes pays 800 and the Summon does not happen. That part follows the rulings. Against a Summon that
  starts no chain (Cyber Dragon's own Special Summon, a Synchro Summon of Stardust Dragon), a Set copy offers
  only the flip, nothing follows, and the monster stays; face-up, the negation is offered to both players and
  works. So the difference is the Summon negation window only. An earlier version of this paragraph said the
  engine never lets a Set copy be flipped and used in one step; that was a reading of the script and of one
  game's option list, and it was wrong for effects. Fixed the same day with the other card-rulings fixes
  ([the audit](edison-card-rulings-audit.md)): a Set copy can now be flipped and used in the Summon window.
- *Super-Nimble Mega Hamster:* the player shows the monster face-up so the opponent sees what was Summoned, then
  turns it face-down. The "Set" line a turn later is that. A logging habit the matcher can write out.
- *Late Traps:* all six are take-backs, the owner says after seeing them (BEAK04/12 turn 13, ELCQ23B/01 turn 2,
  EWCQ03/07 turn 5, EWCQ09/04 turn 3, PBR34/01 turn 8, RGEF01/07 turn 5): the turn player went on too fast and
  stepped back to Main Phase 1 so the opponent could answer the Summon.

**Limits.** The 39 games have not been through `agree_batch.py`, and `review.py`'s new label changes that
tool's stamp, so its cached results are recomputed and `--table` on older folders refuses. A real activation
typed as the very last action of a turn is now refused as a reading, which can cost a game and cannot fake one.
The rendered-log harness makes no `deck_to_field` or Kalut lines, so those two are tested by unit checks and by
the real games only. One game (EWCQ05/15) is still clean but four plays shorter than in the first version, and
which path was right was not established.

### What an independent review of the matcher found (December 8), and what was done

Checked by the reviewer's own replay of four clean games against their logs: every attack line before the end is
answered in order by the attacker the log names, every life-point line is met, the final totals are the log's. The
life-point-gap path can never report a clean game. The decisions file's bookkeeping is right after backtracking.
The problems, all fixed the same day and the tests run again:

- **"What the player chose" was often the matcher's choice.** Where several options left the compared table alike
  the matcher picked by a fixed preference, and preferred activating an optional effect to declining it. Now every
  decision carries its evidence, as above, and declining comes first.
- **Battle positions never had to match:** 22 of the 185 games then called clean ended with a monster in the other
  position. They bind now.
- **Nothing was checked after the log's last card change.** The last attacks, totals and the win are checked, and
  a game that misses them has its own outcome.
- **The review tool's recent events could name a hidden card,** and its name check passed any name that was public
  anywhere. Event lines are now built by a rule for each kind of event: the opponent's draws, Sets and moves
  between hidden places name no card, and an unknown kind of event from the opponent is written without one. Names
  are matched whole and counted against the copies the player sees. Options that are one card in different places
  are no longer merged.
- **Think time** is given only for a choice the log answers with a line of its own.
- **The self-test could not fail.** It can now, as above, and its logs can drop effect lines.

### Review positions

`review.py` turns a game followed with life points equal throughout into "what's the play?" positions for an expert:
the board as the player to act saw it, the last public events, and the legal options with copies of one card in
one place merged. The player's choice, the networks' probabilities and the search's ranking go to a separate key.
Only decisions the log establishes are used. A card the player could not see is written by its place, never by
name, in the board and in the options, and the tool checks that mechanically. Positions are drawn half from
decisions where the networks' first choice is the player's and half from where it is not, in game order.

The first set, 20 positions from game 1 of the IMNCS06 final (Frog Monarch against Vayu Turbo), went to the owner
on December 8 after a second independent review. That reviewer rebuilt all 20 boards by hand from the log and
found no hidden card shown, every board right, and every "played" the log's. It found two things that would
mislead, both fixed before the set was sent:

- A chain prompt did not show the activation it answers when that line sat later in the log.
- This engine offers no "End turn" in a Main Phase 1 where the Battle Phase can be entered, so a player who ended
  the turn appeared to have gone to battle. The option now says it is also how the turn is ended, and the key says
  whether the player then attacked.

The owner then chose to grade only the ten positions where the networks' first choice differs from the player's,
with the key in hand, instead of answering all 20 blind. The replay already says what the player did; what it
cannot say is whether the networks' other move is a mistake.

**The owner's grades (December 8).** All ten are mistakes by the networks; none is "fine too". The reasons fall
into four kinds:

| What the networks got wrong | Positions |
| --- | --- |
| Spending a card for tempo: discarding to Special Summon Swap Frog for 1,000 damage, a card down and open to Mirror Force and Torrential Tribute | 4, 11, 15, 18, 20 |
| Using a flexible card early: Foolish Burial fired before the hand says what it should fetch; Dark Grepher summoned under the player's own set Torrential Tribute | 2, 5, 9 |
| A trap at the wrong moment: Torrential Tribute in the Standby Phase, with the opponent's Normal Summon still to come and Treeborn Frog able to return | 6 |
| The wrong target: a second Vayu for Foolish Burial when the Graveyard needs Sirocco beside the Vayu already there | 12 |

- The small search (budget 64) made the player's move in two of the ten (12 and 15), the networks' mistake in
  five (4, 6, 9, 11, 18), and a third move in three (2, 5, 20). The owner's reasons rule out the search's move in
  2 and 5 as well (both spend a card that should be held); its move in 20, ending the turn, is not graded.
- Half of the ten are one move, the discard for Swap Frog. The owner's rule for it: it is right when a Treeborn
  Frog in hand should go to the Graveyard and a Monarch in hand is waiting for the Swap Frog as its Tribute.
- So in this game a difference from the player is a real error, not another reasonable line. That is one game and
  one expert, and it supports reading the networks' agreement with the players, over the decisions the archive's
  logs establish, as a measure of play.
- Most of these are errors of patience: keeping cards and information for later. A likely cause, not tested: the
  networks were trained against each other and against a simple heuristic, which rarely punish haste.

The owner's own words are kept with the positions, outside the repository.

**When do tournament players make that move?** The owner asked for a look at every game. `swap_frog_look.py` reads
the logs alone (no engine): it follows each hand from the draws and moves, finds every Special Summon of Swap Frog
from the hand, and every own Main Phase 1 entered with Swap Frog and another WATER monster in hand, which is when
the move is possible. Over all 1,827 games of the archive, for the players whose published deck type is Frog
Monarch:

| | |
| --- | ---: |
| Main Phases where the move was possible | 294 |
| The player made it that turn | 73 (25%) |
| With Treeborn Frog in hand | 18 of 49 (37%) |
| Without | 55 of 245 (22%) |
| With no Treeborn Frog or Monarch in hand and Treeborn Frog already in the Graveyard | 15 of 74 (20%) |
| The opponent has no Spell or Trap on the field | 34 of 115 (30%) |
| The opponent has one | 39 of 179 (22%) |

- When they pass on it, the commonest thing they do instead is Normal Summon the Swap Frog (79 of 221), as the
  owner said of position 4.
- Half of the turns in which they make it include a Tribute Summon (36 of 73); of the turns in which they pass, a
  quarter do (50 of 221).
- In all 86 such Summons: the discard is Treeborn Frog 20 times, Dupe Frog 19, a second Swap Frog 18; in 42 a
  monster is then returned to the hand, which is Swap Frog's own effect and gives another Normal Summon of a Frog.
- The other decks that play Swap Frog show the same shape on four times the numbers: 220 of 818 (27%), 36% with
  Treeborn Frog in hand, 14% with neither card in hand and Treeborn Frog already in the Graveyard.
- So the players make this move about one time in four when they can, more with Treeborn Frog in hand. In the five
  positions where the owner called it a mistake the networks gave it 41% to 60%.
- Limits. A log shows what was done, not why. "Possible" is judged when Main Phase 1 is entered; 13 of the 86
  Summons came in a turn that did not begin as one. A Tribute Summon is taken to be a Normal Summon of a Level 5 or
  higher monster. The counts for one deck type are small.

Counts in `tests/edison/reports/position-2026-12-08/swap-frog-look.json`.

Open in the review tool, for games that have what this one does not: a card banished face-down and later returned
is named; a monster Special Summoned face-down is named if the log names it; an option that has no place is named
from its card number; and the events shown are cut by which decision the matcher hung a log line on, which is the
same weakness that hid the chained-to line.

### Do the networks play the players' moves? Designed before its run

One graded game says a difference from the player was an error ten times of ten. `agree_batch.py` asks the same
question of every game the archive's logs let the engine follow: at each decision the log establishes, is the
networks' move the player's?

- **Games:** the first games of the archive run with the fixed matcher (`batch-g1-v2`) that are followed with life
  points equal throughout and whose replay check ends where the matcher did.
- **Decisions:** the review tool's candidates, by its rule and its code. The kinds are a main-phase or
  battle-phase action, a chain prompt, an optional effect, a card to choose and a Tribute; the log must establish
  the choice; there must be two merged options or more; a prompt that only confirms the click before it is left out.
- **Networks:** round 7's three, as in the graded game. The game's script goes once through an engine
  process of its own and must stand at each decision's table and options; then `rank`, a process of its own for
  each network, replays the script up to the decision and gives the network's policy from the acting player's own
  observation, and a search from that view (budget 64, depth 48, four candidates, the
  opponent's list assumed known). The networks' move is the option with the highest mean probability.
- **Figures:** the share of decisions where the networks' move is the player's, the same for the search's move,
  the mean probability the networks give the player's option, and what choosing among the options at random would
  score. Each has a 95% range from resampling the games, and none where fewer than five games hold such a
  decision.
- **Splits:** prompts the player let pass, prompts the player answered by acting, and the player's other moves;
  by kind; by what the player did; by whether either list holds a card the networks do not know; by deck type.
  Where they differ: counts of what the player did against what the networks would do.
- **The Special Summon of Swap Frog from the hand,** where a main-phase decision offers it: how often the player
  made it and what the networks give it. The scripts' own count over every such decision is given beside the
  established ones, because here the rule cuts the other way: a player who holds the Frog is offered the move at
  every main-phase decision, each pass is a decision, and a pass is established more often than the Summon. The
  share taken among established decisions is therefore too low, and the count by turns is the one to set against
  the players' one time in four.
- **A game is left out whole** when any of its decisions cannot be read (the script does not stand at it, a rank
  fails, or the game runs out of time). The summary counts them by cause.
- **Seeds:** the policy uses none. The search of decision k of a game uses 105000000 + 4000 × (a number below 249
  made from the game's event and match) + k. Seeds 105000000 to 105999999 are this tool's.

It gives no verdict. Known limits, before the run:

- A player's move is one strong player's choice, not the right answer. The figure measures likeness to tournament
  play, which the one graded game supports as a measure of play and does not prove.
- **Prompts are counted apart for a reason.** Dueling Book asks a player nothing; the engine asks at every moment
  a card could be chained. A player who holds a card through a turn lets many prompts pass, and each is a
  decision here. The tool's trial read two of these games before this was written: nearly half their decisions
  were prompts the player let pass (113 of 245), and at 83 of them the networks' move was to activate. A third
  trial game went the other way, the networks passing at most. A card that is used up when activated would not
  have been offered again, so many of those counts repeat one choice; how many is not counted. The figure over
  all decisions is led by the prompts, so the three parts are read apart.
- The log establishes what a player did more often than what a player declined. A prompt let pass is established
  only where activating would have changed the cards in a way the log contradicts.
- The games are not a sample of tournament play: both lists published, every card seen in game 1 on its list,
  and followed cleanly, about one in six of those run. They are no shorter than the rest (a median of nine turns
  in the log either way); what else sets them apart is not known.
- The networks know 225 cards. Most tournament lists hold others, which the networks read as unknown.
- The search is told the opponent's list, which the player was not.
- The three networks and their search were trained together; they are not three opinions.
- A slice with few games has a wide range or none. The Swap Frog figures come from a handful of games.

### Result with round 7's networks (December 8)

All 88 clean games were read, none left out: 13,044 decisions, of which 8,446 are candidates (1,901 of the reviewed
kinds are not established by the log; the rest are zone and position choices and the like). The search made 1.34
million rollouts and refused 2% of its deals.

| Decisions | Number | Networks' move is the player's | Search's move is | Probability given to the player's move | Choosing at random |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 8,446 | 57.9% (54.6 to 60.9) | 49.1% (47.4 to 50.8) | 50.2% | 37.7% |
| Prompts the player let pass | 3,561 | 69.9% (63.4 to 76.0) | 47.9% (45.1 to 50.8) | 60.9% | 47.8% |
| Prompts the player answered by acting | 579 | 76.3% (73.0 to 79.7) | 78.8% (75.1 to 82.4) | 64.7% | 46.7% |
| The player's other moves | 4,306 | 45.4% (43.4 to 47.6) | 46.1% (44.1 to 48.2) | 39.4% | 28.2% |

By what the player did, over all decisions but the prompts let pass (the ten commonest; an activation counts
whether it answers a prompt or not):

| The player | Number | Networks' move is the player's | Search's move is | Choosing at random |
| --- | ---: | ---: | ---: | ---: |
| Activates a card or effect | 1,202 | 59.9% | 59.7% | 32.6% |
| Chooses a card | 746 | 53.8% | 57.9% | 34.2% |
| Ends the turn | 560 | 31.6% (26.5 to 37.0) | 40.5% | 31.0% |
| Sets a Spell or Trap | 531 | 30.3% | 28.1% | 26.5% |
| Goes to the Battle Phase | 513 | 20.7% (17.0 to 24.5) | 23.8% | 27.9% |
| Normal Summons | 401 | 53.9% | 50.6% | 13.8% |
| Attacks directly | 323 | 74.9% | 75.5% | 41.4% |
| Attacks a monster | 206 | 85.4% | 77.2% | 41.6% |
| Special Summons | 148 | 71.6% | 58.8% | 21.8% |
| Sets a monster | 110 | 43.6% | 43.6% | 15.5% |

- **The networks play the players' move far more often than chance, and in under half of the player's own
  moves:** 45.4% against 28.2% for choosing at random.
- **They know what to do and not when to stop.** Where the player Summons, attacks or activates, the networks
  mostly would too. Where the player ends the turn or goes to the Battle Phase, the networks' move is that no
  more often than chance. At the 2,925 main-phase decisions the player leaves the Main Phase in 1,073; the
  networks would leave in 283 of those and go on in 790, most often by activating something (287), Setting a card
  (172), a Normal Summon (146) or a Special Summon (143). Where the player goes on (1,852), the networks would
  leave in 112. This is the haste the owner graded in one game, now over 88 games between 25 deck types.
- **The search at this budget is no nearer the players than the networks alone,** and at prompts the player let
  pass it is at chance (47.9% against the networks' 69.9%): with 64 rollouts between two options its choice there
  is mostly noise. Its top is the networks' top in 5,384 of the 8,446 decisions.
- **Prompts let pass: seven in ten.** The two-game trial's figure (27%) was one game's. The commonest difference
  of all is still a prompt the player let pass and the networks would answer (1,061 decisions), for the reason
  given under the limits: one held card is asked about many times.
- **Cards the networks do not know make no difference these figures show.** With no such card in either list
  the networks' move is the player's in 54.2% of decisions (25 games), with one in the player's own list 61.0%
  (63 games), the ranges overlapping. Where such a card is among the options (482 decisions) it is 48.3% (37.7 to
  57.5).
- By deck type of the player: Gladiator Beast 71.6% (21 games), Hero Frog 62.5%, Frog Monarch 61.5% (8 games),
  Blackwing 57.8% (41 games), Vayu Turbo 48.2% (36 games). These mix the three parts in different shares and are
  not a ranking of how well each deck is played.
- **Swap Frog.** In 14 games a main-phase decision offers its Special Summon from the hand: 136 decisions in 47
  turns of a player. The players make it in 10 of those turns (21%, as the archive-wide count of one in four). At
  the 123 such decisions the log establishes, the networks' move is that Summon in 64 (52%, 41 to 60), and they
  give it 35% on average, the same whether the player then made it or not.

What this does not say: that a difference from the player is a mistake each time (one graded game says so, ten
of ten); or how the networks would score against these players. Totals are in
`tests/edison/reports/position-2026-12-08/agree-round7.json`.

**The wider networks, on the same decisions.** The measure the [wider pilot](edison-wide-pilot.md) is for can now
be taken. The tool is run twice more under the wide switch, on the same games: once with the three widened start
networks, which read the 116 added cards as unknown (the twins), and once with the three whose new rows were
taught by self-play (round 1,920). These two runs give the search its smallest budget, to save the time: only the
networks' own policies are read from them, and their search figures are not reported. `--compare` then gives, over the decisions both read, the
taught networks' figures less the twins': the share where the networks' move is the player's, and the probability
given to the player's option, each with a range from resampling the games.

- **Teaching the cards moves the networks toward the players** if the range of the difference in the probability
  of the player's option, over the player's other moves in games where a list holds a card only the wide map
  knows, is wholly above zero. **Away from them** if wholly below. **Not shown** otherwise.
- The same difference over all decisions, by part, and in the games where no list holds such a card is shown
  beside it. In those last games the two sets must agree exactly, since no new card is on the table; that is a
  check, not a result.
- The twins are the round-8 networks, not round 7's, so their own figures also say what one more round did.
- Limits: the taught rows won one point in a hundred games against the twins, so a small difference here is the
  expectation. Only cards among the 116 are newly known; most lists hold others still unknown.

### Result with the wider networks (December 8)

Both runs read all 88 games, none left out. In the 26 games where no list holds a newly known card the two sets
give the same probabilities and the same move at every one of 2,997 decisions, as they must.

| | Decisions | Twins | Taught less twins |
| --- | ---: | ---: | ---: |
| **The reading:** probability of the player's option, the player's other moves, games where a list holds a newly known card (62 games) | 2,722 | 39.44% | **+0.12 points (0.03 to 0.23)** |
| Networks' move is the player's, the same decisions | 2,722 | 46.77% | −0.15 points (−0.54 to +0.27) |
| Probability of the player's option, all decisions | 8,446 | 50.1% | +0.11 points (0.05 to 0.19) |
| Networks' move is the player's, all decisions | 8,446 | 58.3% | −0.08 points (−0.34 to +0.14) |
| Probability, where the player's own list holds a newly known card | 3,109 | 50.3% | +0.28 points (0.12 to 0.48) |

- **By the reading stated beforehand, teaching the cards moves the networks toward the players:** the range is
  wholly above zero. **The size is a tenth of a point of probability,** and the networks' move is the player's no
  more often: the two sets choose differently at 46 of those 2,722 decisions and at 69 of all 8,446. For play this
  is nothing. It agrees with the games: one point in a hundred against the twins.
- **Knowing more cards is not what separates these networks from the players.** The twins are round 8's
  networks, and their figures are round 7's over again: 46.0% of the player's other moves against 45.4% (+0.58
  points, 0.17 to 1.00), and the same habit at main-phase decisions (the player leaves in 1,073, the networks
  would leave in 288 of them; 283 for round 7). Neither one more round of search labels nor 116 more known cards
  moves the measure by a point, while the distance to the players is tens of points.
- The two runs' search figures are from the smallest budget and are not results.

Totals in `tests/edison/reports/position-2026-12-08/`: `agree-wide-twin.json`, `agree-wide-taught.json`,
`agree-compare-twin-taught.json`, `agree-compare-round7-twin.json`.

### Does a larger search stop where the players stop? Designed before its run

The networks go on where the players leave the Main Phase. The search at 64 rollouts over four candidates is a
little nearer the players there (it ends the turn with them in 40.5% of those decisions, the networks in 31.6%)
and is mostly noise. Whether the engine's own judgment, given room, prefers the players' move decides what can
teach the networks to stop: search labels can only teach what the search prefers.

- **Decisions:** the main-phase candidates of the same 88 games (2,925 with the round-7 networks), by
  `agree_batch.py --kinds select_idlecmd`.
- **Search:** budget 512, depth 48, every option a candidate, the same seeds; round 7's three networks.
- **Figures,** apart for the decisions where the player leaves the Main Phase and where the player goes on: how
  often the search's move is the player's and how often the search would leave; and, where the networks' move is
  not the player's and the search tried both, the search's estimate of the player's move less its estimate of the
  networks' move, in points of winning chance, with a range from resampling the games.
- **The search prefers the players' move** if, where the player leaves, that difference is wholly above zero.
  Search labels at this budget would then teach stopping, and the label rounds so far were too small or too
  narrow in candidates to do it.
- **The search prefers going on** if it is wholly below zero. More labels of this kind would then teach the
  opposite, and the cause is in what the search plays out: these networks on both sides, the opponent's list
  known, a value fitted to their own games.
- **Not shown** otherwise.

Known limits, before the run: the estimate is the mean result of playouts by the same networks, who may not punish
what a tournament player would; the search knows the opponent's list; an estimate from about a hundred playouts an
option has an error of several points, so only the mean over many decisions is read; the players' move is not
proven right.

### Result of the larger search (December 8)

All 88 games were read, none left out: 2,925 main-phase decisions, 4.37 million playouts, 1,632 deals refused.
Every option was searched, with 1,536 playouts a decision over the three networks (about 360 an option where the
player leaves, 240 where the player goes on, more than the hundred the limits above assumed).

| | Decisions | Networks | Search, 512 over every option |
| --- | ---: | ---: | ---: |
| Move is the player's, all main-phase decisions | 2,925 | 37.7% (35.2 to 40.3) | 39.4% (37.2 to 41.7) |
| Would leave the Main Phase, where the player leaves | 1,073 | 283 (26.4%) | 435 (40.5%) |
| Would leave the Main Phase, where the player goes on | 1,852 | 112 (6.0%) | 245 (13.2%) |

| Where the networks' move is not the player's and both were searched | Decisions | Player's move less the networks', points of winning chance | Player's move has the higher estimate |
| --- | ---: | ---: | ---: |
| The player leaves the Main Phase | 772 in 83 games | +0.19 (−0.48 to +0.88) | 49.1% (44.9 to 53.3) |
| The player goes on | 1,016 in 88 games | +0.60 (+0.12 to +1.06) | 53.7% (50.8 to 56.4) |

**Reading, by the rule above: not shown.** Where the player leaves, the range holds zero. A search of 512
playouts over every option values the players' stopping move and the networks' next move the same, to within a
point of winning chance either way, and picks the players' side in half of those decisions.

What follows from it:

- **Search labels of this kind will not teach the networks to stop, and will not teach against it.** The search
  leaves the Main Phase more often than the networks do, but it does so where the player goes on as well as where
  the player leaves (13.2% against 6.0%), and over all main-phase decisions its move is the player's no more often
  than the networks' move is.
- **The games these networks play among themselves do not show the habit as a mistake.** The owner graded ten of
  ten such disagreements as the networks' mistakes. By the playouts, a stop and one more move come to the same
  result on average. Two explanations fit and this run does not separate them: each such decision is worth less
  than a point against these networks, or the networks as opponents do not punish what a tournament player would.
  Either way, win rate between these networks is a poor measure of this habit.

Looked at after the run, not readings (six splits of the first row were made, so one may stand apart by chance):

| The player leaves; split | Decisions | Player's move less the networks', points |
| --- | ---: | ---: |
| The player ends the turn | 376 | +0.93 (+0.14 to +1.75) |
| The player goes to the Battle Phase | 396 | −0.51 (−1.46 to +0.56) |
| The networks would Special Summon | 141 | +2.09 (+0.85 to +3.45) |
| The networks would Activate | 281 | +0.36 (−0.85 to +1.69) |
| The networks would Set | 169 | −0.54 (−1.55 to +0.60) |
| The networks would Normal Summon | 139 | −0.46 (−1.62 to +0.86) |

The one lead is the Special Summon: where the player stops and the networks would Special Summon, the search
sides with the player by two points. That is the kind of move the owner named (Swap Frog from the hand with no
use for it). It was found by looking, on the same games, and needs its own test before it is relied on.

The differences between two options at one decision are small against the noise: the mean size of the difference
is 4.5 points where the player leaves, and playout noise alone would give about 3 if the options' playouts
were independent. In 18 decisions where the player leaves and 16 where the player goes on, one of the two moves
had no estimate and the decision is left out of the second table.

Totals: `tests/edison/reports/position-2026-12-08/agree-round7-main-b512.json`.

Human logs and decklists are kept outside the repository, with the players named A and B.

## Limits

- The search is told the opponent's list and deals the unseen cards evenly from it. A real opponent's list is known
  here only because the tournament published it.
- The networks know 225 cards. A list with others is piloted partly blind, and their opinion on those cards means
  little, until the networks are widened.
- Games after the first in a match use lists that are partly assumed: the log shows side cards coming in, not what
  went out.
- A position is one moment of one game. What the player did there is one strong player's choice, not the right answer.
