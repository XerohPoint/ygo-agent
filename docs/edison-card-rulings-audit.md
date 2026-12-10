# Card rulings audit: every card the networks know

**Status: measured December 9, 2026, at the owner's request. The engine differed from the Edison rulings in 29
ways: 27 seen in a duel and two more by the owner's rulings on what was seen. One reported at first, the
Gladiator Beast tag-out under Skill Drain, was the test's mistake and is not a difference. The owner said to
fix them. 22 script fixes covering 26 of the 29 are written, reviewed independently and merged on the local
branch (December 9): the merged engine passes the certification (619 of 619) and 221 ruling cases, with 13
recorded failures, three of them new. Those three need the core and wait for the owner's decision (D13 to
D15). The binaries in use (the board, the matcher, the search) are not rebuilt yet, and nothing is pushed.**

## What was checked

- **Cards:** the 225 rows the networks know, less three tokens: 222 cards. Two have no effect and no script
  (Blue-Eyes White Dragon, Flamvell Guard).
- **Rulings:** the Edison rulings and Edison card text that edisonformat.net shows on each card's page, which it
  loads from one data file a card in a public repository. Fetched December 9, 222 files, kept outside the
  repository (`build/edison-rulings-2026-12-09/cards/`). The site's robots file allows reference use and
  forbids training on its content; nothing is trained on it and no ruling text is copied here. Mystical Space
  Typhoon, Thestalos and Raiza have no Edison rulings there; 45 cards in all have no ruling point to check.
- **First pass, by reading:** two reviewers compared each ruling point with the card's script (and the Edison
  overrides in `historical_scripts.h`, and the patched core where the point turns on it). 504 points:

  | Class | Points |
  | --- | ---: |
  | The script agrees | 333 |
  | Decided by the core's general rules, nothing in the script against it | 72 |
  | Already covered by the November conformance matrix | 38 |
  | The script differs (suspected) | 44 |
  | The core is suspected | 6 |
  | Cannot be told by reading | 11 |

- **Second pass, in the engine:** two testers took the suspected points, 37 items, and played each out with the
  position loader from stacked Decks by legal play, most with a control run that shows the effect working when
  the suspected cause is taken away. Their scripts and transcripts are in
  `build/edison-rulings-2026-12-09/tests/part{1,2}/`; the verdicts are in
  `tests/edison/reports/card-rulings-2026-12-09/`. A suspicion counts below only if it was seen in a duel.

This is not the whole of the rules. A ruling the site does not give is not checked, and the 72 points the core
decides were read, not played.

## Differences seen in the engine

Ordered roughly by how often they would matter in play.

| Card | The ruling | The engine |
| --- | --- | --- |
| Royal Oppression | A Set copy can be flipped and used against a Summon that starts no chain | Only the flip is offered (Cyber Dragon, a Synchro Summon); the monster stays. Against an effect it works as ruled. |
| Future Fusion | Royal Oppression can answer its activation and cannot answer the Standby Phase Summon | The reverse on both counts |
| Machina Gearframe (Unions) | An effect that destroys the Union and its monster together destroys both | The Union goes and the monster stays (Icarus Attack on both, Black Rose Dragon) |
| Deck Devastation Virus | A "?" ATK monster in the hand counts as 0 and is destroyed | Tragoedia in hand survives, and one drawn later |
| Dimensional Prison | If the attack is stopped in the same chain (Fiendish Chain), the attacker is still banished | It stays on the field |
| Red Dragon Archfiend against a Defense Position D.D. Warrior Lady | Its effect resolves before hers can activate | One chain; both are banished |
| Shrink | Chimeratech Fortress Dragon goes to 0 at once | Half for the turn, then 0 from the End Phase on |
| Shrink | A second copy does not halve again | 1900, 950, 475 |
| Koa'ki Meiru Drago | Future Fusion cannot be activated for a LIGHT or DARK Fusion | It can |
| Koa'ki Meiru Drago | Still applies when it is destroyed by battle | Tragoedia is Special Summoned off that damage |
| Elemental HERO Stratos | Stardust Dragon cannot negate the destroy effect; zero may be destroyed | Stardust is offered; one card must be destroyed |
| Armory Arm | Damage is the destroyed monster's ATK on the field | Its ATK in the Graveyard (1700, where it was 2700 on the field) |
| Gladiator Beast Darius | If Darius leaves or is flipped before or after, the revived monster is no longer negated | It stays negated in all three cases |
| Gladiator Beast Secutor | Negated once, it does not activate again | Activates again, four times against Light and Darkness Dragon |
| Gladiator Beast Secutor | With one free zone it Summons one | Summons none |
| Gladiator Beast Samnite | A negation that has ended does not take away "Summoned by a Gladiator Beast" | After Forbidden Chalice the turn before, the search is not offered |
| Gladiator Beast Heraklinos | Its negation resolves even if it is no longer face-up | Flipped by Book of Moon in the chain, nothing is negated |
| Archlord Kristya | Under Skill Drain it does not return to the Deck | It returns to the top of the Deck |
| Evil HERO Infernal Prodigy | Draws in the End Phase even if banished from the Graveyard before then | No draw |
| Beckoning Light | If a chained card leaves too few LIGHT monsters, it resolves with no effect: nothing discarded, nothing added | The whole hand is discarded and nothing added |
| Ehren, Lightsworn Monk | A Set Flip monster it shuffles into the Deck activates its Flip Effect | Never activates (Ryko) |
| Charge of the Light Brigade | Needs four cards in the Deck | Activates with three and searches nothing |
| Super-Nimble Mega Hamster | The Flip Effect is mandatory | Optional, and not activated with no Beast in the Deck |
| Soul Exchange | The target can be Tributed after it is flipped face-down | It cannot |
| Super Rejuvenation | An opponent's Dragon you Tribute counts for you | No card drawn |
| Ultimate Offering | Can be chained to itself with one monster in hand | Not offered |
| Chimeratech Overdragon by Future Fusion with Cyber Phoenix face-up | Future Fusion's link is negated | Overdragon is destroyed when Future Fusion goes; whether the negation ever applied was not isolated |

## Reported as seen, then found wrong

**The Gladiator Beast tag-out under Skill Drain is not a difference.** The first version of this report listed
it at the top as seen in a duel. The fixer wrote tests for seven Gladiator Beasts and all pass on the unfixed
engine: with Skill Drain face-up the tag-out is offered as a yes or no question, because it is then the only
optional trigger, and the audit's test answered no without recognising the question. Its control run had Skill
Drain face-down, where the offer comes as a chain prompt. So the engine follows the ruling, and the count of
differences is 29, not 30. Every other difference is being checked a second time the same way: a fix is only
made after a test of the ruling fails on the unfixed engine.

## Suspected by reading and refuted in the engine

The engine follows the ruling: Royal Oppression flipped and used against an effect; Ultimate Offering flipped
and used at once; the Lightsworn End Phase effects (each its own chain); Icarus Attack with an opponent's
face-down Winged Beast; Blackwing - Sirocco's attack lock after its target is flipped; Drill Warrior returning
with no free zone; Black Whirlwind with Blizzard as Chain Link 1.

## The owner's rulings (December 9)

- **Ancient Fairy Dragon:** if it leaves the field and is Summoned again the same turn, it can use its effects
  again. The engine's limit is by turn whatever happens to the card: a difference.
- **Flip Flop Frog:** it can return its owner's monsters too. The engine returns only the opponent's: a
  difference.
- **Neo-Spacian Grand Mole against a Token:** Mole goes back to the hand. The engine does that.
- **Icarus Attack and Soul Exchange:** both rulings stand (an own face-down Winged Beast may be Tributed, an
  opponent's through Soul Exchange may not). The engine does that.
- **Shrink:** every monster whose ATK is set by its own effect goes to 0, as Chimeratech Fortress Dragon does.
  A Gladiator Beast Laquari at 2100 becomes 900: half its printed ATK, not half of 2100 and not 0.
  Tragoedia is not one of them: Shrink does not make its ATK 0, because its printed ATK is "?" and not 0, and
  it keeps what it gains from the hand (the owner, the same day, and Tragoedia's own ruling).

With the first two, the differences come to 29. The owner said to fix them. The fixes are being made in
two separate worktrees (`rulings-fix-a`, `rulings-fix-b`), as script overrides wherever a script can do it, each
with a test that fails before and passes after; a difference that only the core can fix is recorded as a known
failure with the change it needs, and is decided separately.

## Not tested

A "?" ATK monster face-down on the field under Deck Devastation Virus; Samnite after Book of Moon (only the
Forbidden Chalice case was run); Grand Mole when its target cannot return (no card in the pool sets it up);
Mega Hamster with no free zone; rulings that need a card outside the pool (Macro Cosmos, Interdimensional Matter
Transporter, Gren Maju Da Eiza, Protector of the Sanctuary).

## The fixes (December 9)

Every fix is a card override under rule 1 in `historical_scripts.h` with a conformance test of the ruling that
fails on the unfixed engine and passes after; the certification (619 fixtures) passes before and after, and
every earlier conformance case is unchanged. Each group was written by one helper and read by another against
the rulings. With both groups merged: certification 619 PASS, 0 FAIL, the replay identical;
conformance 141 tests, 234 rule cases, 221 pass and 13 recorded failures (the ten of before and D13 to D15), no
control or setup failure.

**Group A, merged on the local branch** (tests 500 to 514): Royal Oppression (a Set copy can be flipped and
used against a Special Summon that starts no chain, 800 paid; not against a Normal or Flip Summon, not in the
Damage Step, not twice in one window); Future Fusion (Oppression answers the activation and not the Standby
Phase Summon; under Koa'ki Meiru Drago no LIGHT or DARK Fusion Monster can be named; no destruction when it left
the field negated, which was the Overdragon and Cyber Phoenix case); Deck Devastation Virus ("?" ATK is 0 in the
hand); Dimensional Prison (the attacker is banished though the attack was stopped in the chain; not after a
control change, a flip face-down or Negate Attack); Shrink (below); Stratos (the number destroyed is chosen at
resolution, none allowed, and Stardust Dragon cannot answer); Armory Arm (ATK on the field); Ancient Fairy
Dragon (once per turn for each copy on the field, a new card after leaving the field or being flipped
face-down); Flip Flop Frog (its owner's monsters too); Charge of the Light Brigade (four cards needed); Mega
Hamster (mandatory, the Summon chosen at resolution); Soul Exchange (the target can be Tributed after being
flipped face-down; Icarus Attack still cannot take it); Super Rejuvenation (a Tributed Dragon counts for the
player who Tributed it); Ultimate Offering (can be chained to itself; once in the chain where it was flipped).

*Shrink.* Chimeratech Fortress Dragon and Chimeratech Overdragon go to 0 and stay there until the End Phase; a
second Shrink does not halve again; Tragoedia keeps its gain, because its printed ATK is "?" and Shrink does
not make it 0 (the owner). Gladiator Beast Laquari at 2100 was found by the review: the unfixed engine gave
1050, then 1800 after the End Phase and 1800 on every later Summon by a Gladiator Beast, because Shrink's effect
removed Laquari's own for the rest of the duel. Now it is 900, then 2100 again from the End Phase and on every
later Summon by a Gladiator Beast. The 900 is the owner's ruling (December 9) and the Edison card text: half
the printed ATK of 1800. The site's Shrink ruling speaks of half the original ATK, which would be 1050.

**Group B, merged on the local branch** (tests 550 to 561): Darius (the revived monster is negated only while
Darius is face-up on the field and linked; the exception for Darius banished by Bottomless Trap Hole as the
ruling words it, after the review found the first version wider than the ruling); Secutor (no second activation
after a negation; with one free zone one Gladiator Beast is Summoned and the other is destroyed by game
mechanics, with none both are); the Summoned-by-a-Gladiator-Beast status of Samnite, Laquari and Secutor (kept
through a negation that has ended, lost when flipped face-down; Laquari's by analogy, having no ruling of its
own); Heraklinos; Archlord Kristya; Evil HERO Infernal Prodigy; Beckoning Light; Unions destroyed together with
their monster.

**Needed the core; fixed in core revision r7 (below).** A core change is a new certified package and was the
owner's decision. The table is the state before it.

| Defect | Difference | What the core would need | What else it touches |
|---|---|---|---|
| D13 | Red Dragon Archfiend against a Defense Position D.D. Warrior Lady: one chain, both banished | A step of its own after damage calculation in which Archfiend's destruction resolves before the other effects | A new response window in every Damage Step |
| D14 | Koa'ki Meiru Drago destroyed by battle no longer stops Tragoedia | A monster destroyed by battle keeps its continuous effects until it leaves the field | Every such monster in that window: Jinzo, Kristya, ATK boosts |
| D15 | Ehren shuffles a Set Flip monster into the Deck and its Flip Effect never activates | A Flip Effect whose trigger was raised on the field may activate wherever the card is now | Flip scripts would run with their card off the field |

**One cause for the three: the Damage Step's sub-steps (the owner, December 9).** The owner pointed out that
Edison's Damage Step has seven sub-steps and the present game does not. The site's compendium lists them
(paraphrased): 1 start; 2 a face-down target is flipped, its Flip Effect not yet activated; 3 before damage
calculation; 4 during damage calculation; 5 after damage calculation: damage is dealt, what is destroyed is
decided, effects on inflicting battle damage activate; 6 monsters destroyed by battle stop applying their
effects, "after damage calculation" effects and Flip Effects activate on one Chain; 7 the destroyed monsters
go to the Graveyard and their effects activate. Its card rulings place Tragoedia in sub-step 5, say a battle-
destroyed Drago or Kristya stops applying in sub-step 6, and have Red Dragon Archfiend's destruction resolve
before Flip Effects and D.D. Warrior Lady.

The core (`processor.cpp`, the battle's cases 27 to 34) has the present game's shape. Damage is dealt in case
27 and nothing may respond; case 30 marks the destroyed monsters, from which moment their effects are off
(`effect.cpp`, `is_available`); cases 31 and 32 then open one window in which damage triggers, "after damage
calculation" effects and the delayed Flip Effects all share a Chain. Sub-steps 5 and 6 are one step there,
entered with the destroyed monsters already silent. That is D13 and D14 exactly, and D15 is the same window's
Flip Effects refusing a card that left the field in sub-step 3.

So the change to put to the owner is one, not three: under the Edison rule, a window of its own after damage
is dealt and before the destroyed monsters are marked (sub-step 5), then the present window (sub-step 6), with
a Flip Effect raised in sub-step 2 allowed to activate there though its card has left. Not yet read: the
compendium's diagram of which effects trigger in which sub-step (it is a picture, and fetching it needs the
owner's yes). It also changes more than the three cases: a monster Special Summoned in sub-step 5 (Gorz,
Tragoedia) is on the field when a Flip Effect chooses its target in sub-step 6, and each player gets one more
moment to respond in a Damage Step.

**The core change (core revision r7, December 9, on the owner's yes).** The compendium's three diagrams were
read; they agree with the text above (sub-step 5 is labelled "Post Calculation", sub-step 6 "After
Calculation"). Under the Edison rule only, and not in a damage calculation that a card effect runs:

- **Sub-step 5 is a window of its own** (`processor.cpp`, the battle's new cases 35 to 37). Battle damage
  triggers activate there. In r7 it was entered from case 27, before the destroyed monsters are marked, so a
  battle-destroyed monster still applied its effects there as the site rules; revision r9 below moves it
  after the marking, on the owner's ruling. No Chain can be started there with a Spell Speed 2 effect that
  answers no event; once a trigger starts a Chain, the usual responses are allowed.
- **The window is always opened and is silent.** A player with nothing to choose gets no message
  (`playerop.cpp`, `select_chain`), so an ordinary battle sends exactly what it did, and what a player is
  sent depends only on public events and on that player's own options. A first version (r6, never merged)
  opened the window only when something might respond, and decided that by looking at hands and Set cards:
  the review found that a Gorz, Tragoedia or Damage Condenser that could not even be activated changed both
  players' messages. The environment never showed those prompts to a network, but the raw messages did.
- **Red Dragon Archfiend's destruction is in sub-step 5** (an override on a new event, `EVENT_BATTLE_END`,
  raised there). In a damage calculation run by a card effect (Magical Arm Shield) it stays where it was.
- **D.D. Warrior and D.D. Warrior Lady need to be on the field** as the monster that battled (overrides): the
  Archfiend ruling names them. Destroyed by Archfiend's effect, neither activates.
- **Marshmallon still inflicts its 1000** when Archfiend's effect destroys it after it was attacked face-down
  (the owner's ruling, December 9; an override removes the script's Monster Zone check). By the same ruling,
  and with no ruling of their own, the other "after damage calculation" effects of an attacked monster are
  left to activate after it has left in sub-step 5: Wall of Illusion and Kelbek return Archfiend, Electric
  Lizard and Steel Scorpion activate from the Graveyard. No test pins those four. Red Dragon Archfiend/Assault
  Mode is not changed (its destruction stays in sub-step 6).
- **A trigger on the card's own flip, raised while the attack's flip is delayed, may activate after the card
  has left the field** (a chain flag, `CHAIN_FLIP_DELAYED`). The scripts do not tell a Flip Effect from an
  "if flipped face-up" trigger, so Snowman Eater, Royal Keeper and Cobraman Sakuzy activate from the Deck
  after Ehren as Ryko does. The owner was asked about Snowman Eater and has not answered.

What it changes besides the three cases: an effect on battle damage now resolves before the "after damage
calculation" effects instead of sharing their Chain, a Trap that answers battle damage is offered in sub-step
5 and not again in sub-step 6, and hint 43 comes after a sub-step 5 Chain. After Ehren, an optional Flip
Effect puts a yes-or-no prompt on a card in its owner's Deck: the environment shows the card without its
position, and the game goes on (certification 089A and 089B). **A new way for a game to be voided:** when the
flipped monster was controlled by its owner's opponent (Creature Swap), the prompt names a card in the other
player's Deck and the environment aborts the game, as it does for every such prompt (089C pins this; it is
not fixed). Not covered by any pool card and so not run: a forced quick effect on battle damage, and a card
effect running a damage calculation inside sub-step 5.

Evidence, on binaries built the usual way from the tree as committed: conformance tests 559 to 577 (D13 to
D15 are no longer recorded failures; 273 cases, 263 pass, the ten failures are the older recorded ones, no
pinned Rule 5 observation moved), the certification 622 of 622 with the deterministic replay check, and the
native part's 539-case trace byte-identical to revision r5's. The Rule 5 side of these fixtures is now
pinned (`tests/edison/conformance/control_observations.json`), because a control case passes whatever it
observes. Two independent reviews with deliberately broken builds: the first found the hidden-card leak and
that the first version's rule for monsters that left in sub-step 5 was wider than the one ruling behind it;
the second found D.D. Warrior uncovered and a dead clause in the Marshmallon override, both fixed. Broken
builds the tests do not catch: the D.D. Warrior Lady override written with a plain location check (no test
tells it from "the monster that battled"), and the Edison gate removed from the event raised in an
effect-run damage calculation (no Rule 5 script reads that event).

The certified module, the search binaries and the board's binary are still built on revision r5.
`tools/edison/play/build.sh` and the pinned `tools/edison/forward_model/build.sh` expect r5 and refuse this
tree until changed; `heldout/stage_b.py` (frozen) pins the r5 module's hash. The position loader's build
script names its own core and follows `xmake.lua`.

**The owner's ruling on Drago, and core revision r9 (December 10).** The rematch on r7 stopped one archive
game earlier than before (DSENQ02 match 02): a Koa'ki Meiru Drago attacks, loses to Honest, and its controller
Special Summons Tragoedia with Drago still on the field. Asked, the owner ruled that the Summon is legal,
against the site's ruling that a battle-destroyed Drago or Kristya still applies in sub-step 5. So D14 is
withdrawn: a monster destroyed by battle stops applying its effects before the effects of sub-step 5
activate, as the core had it. Kristya is treated as Drago by analogy (the owner ruled on Drago).

- **r8, never merged:** the losers were left unmarked and the core's own availability check silenced them
  during the window. The gate showed it was not enough: quick effects of a battle-destroyed monster are kept
  off only by the scripts' own reading of the mark (68 pool scripts read it), and a battle-destroyed Light and
  Darkness Dragon still negated Tragoedia.
- **r9:** sub-step 5 is entered from case 30, after cases 28 to 30 have marked the monsters destroyed by
  battle, and returns to case 31. In sub-step 5 the loser is in exactly the state it had in the old single
  window. What remains of the change against revision r5: battle damage effects and Red Dragon Archfiend's
  effect get a Chain of their own before the "after damage calculation" effects, no free Chain start there,
  the silent window, the flip triggers after the card has left, and the overrides. Archfiend's effect still
  destroys a marked Defense Position monster by effect: the monster's "destroyed by battle" effect does not
  activate and a battle-destroy redirect no longer applies to it (read, and run for Giant Rat, the two D.D.
  monsters and, by the reviewer, Mystic Tomato).

Evidence for r9, on binaries built the usual way: conformance 274 cases, 264 pass, the ten older recorded
failures, no pinned Rule 5 observation moved; the certification 622 of 622 with the deterministic replay
check. 560A (Drago) and 564A (Kristya) now expect the Summon and fail on r7; 560C (Light and Darkness Dragon
chains and negates nothing) fails on r7 and r8. The Archfiend, Marshmallon, Flip and message-stream fixtures
give what they gave on r7. A third independent review found no defect: r9 equals r5 on every probe of a
battle loser (Drago, Kristya, Light and Darkness Dragon, Stardust Dragon, Horus LV8, Heraklinos, Thought
Ruler Archfiend, Jinzo against a Set Trap, King Tiger Wanghu), and its five broken builds are all caught,
one only by the Rule 5 pins and one only as a timeout. Not run by anyone: a banishing attacker's redirect, a
destruction replacement, and Gorz against a negating loser.

**What the networks will meet that they were not trained on.** Secutor asks which of two Gladiator Beasts to
Summon when one zone is free; Samnite's search is offered after a Forbidden Chalice has worn off; Laquari is
2100 in more positions; Infernal Prodigy draws from the banished pile. From group A: a Royal Oppression option
in the Special Summon window, and Oppression offered against Future Fusion's activation and on every Hamster
flip; a yes-or-no question when Stratos's destroy effect resolves and when Hamster's resolves, Hamster's old
question gone; Ancient Fairy Dragon's effects offered again after a new Summon; Flip Flop Frog offered whenever
it flips, with its owner's monsters in the list; a face-down Soul Exchange target in Tribute lists; Ultimate
Offering as a repeated chain option.

## What a fix involves

A fix needs a conformance fixture that fails before and passes after, the certification rerun, and an
independent review, as the November defects had. The networks were trained on the present behaviour, and the
board server must be restarted to play with a changed script. After the fixes are merged every binary is
rebuilt, and the matcher's batch and the players' rows are made again on the fixed engine.

Done on December 9 for the position binary, the matcher's batch and the players' rows
([the loader's write-up](edison-position-loader.md), `batch-g1-v6`): 174 of 486 games follow cleanly as before,
two more through Royal Oppression as fixed, two fewer for the search's cost. The search binaries and the
board's binary are not rebuilt.

Done on December 10 for core revision r7 (`batch-g1-v7`, `rows-v4`): the position binary is rebuilt on it
(its build script names its own core now; the forward model's stays pinned to r5), the batch gives the same
totals with the 174 clean games byte-identical, the players' rows are byte-identical to the last set, and
the parity check on every 20th real row passes (881 rows of 172 games, three networks, no failure). One game
in the archive contradicts the Drago ruling (DSENQ02 match 02, in the loader's write-up): the owner is asked.

Done again on December 10 for core revision r9 (`batch-g1-v8`, `rows-v5`): the position binary is rebuilt on
it, the batch gives the same totals, 485 of the 486 games are byte-identical to the r7 batch and DSENQ02 match
02 follows to turn 4 as it did before r7; the players' rows are byte-identical again and the parity check
passes (881 rows of 172 games, no failure). The loader's write-up names one prompt that is asked differently
since r7 in a game that is not followed.
