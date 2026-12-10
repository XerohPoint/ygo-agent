# Learning from the players' games: design

**Status: design, written December 9, 2026 at the owner's request, who said to start stage 0 the same day.
Stage 0's row writer is built, reviewed independently and fixed (`tools/edison/players/`). On the engine with
the card-rulings fixes the matcher follows 174 of the 486 games cleanly, and the rows written from them are
17,608 (exam 5,170 from 50 games, validation 4,036 from 39, training 8,402 from 85), the same probabilities as
the engine's own ranking to about one part in 100,000, no row changed by the opponent's hidden cards. The value
head is described below: two or three turns before the end it tells the winner better than counting cards
does, earlier it does not. The baseline by part is taken: round 7 plays the player's own move 45% of the time
on each part, as on the first 88 games.
Nothing is trained or played.**

## The problem, and why this is the next thing to try

The networks beat each other and lose to the owner by cards: they act where a tournament player stops. Three
ways of teaching them otherwise have now been measured, and two do not work.

| Teacher | What was measured | Reading |
| --- | --- | --- |
| The search | 512 playouts over every option at 2,925 main-phase decisions of tournament games ([loader](edison-position-loader.md)) | Values the player's stop and the networks' next move the same, to within a point. It will not teach stopping. |
| Results of games between networks | Three exploiters, 61,440 games each ([league design](edison-league-design.md), stage 1) | The copies ended 3.5 points weaker. The learner's training loses ground from these networks, and games between them do not punish the habit. |
| The players' own moves | The owner graded ten positions where the networks differ from the player: ten of ten are the networks' mistakes. Where the player leaves the Main Phase the networks would leave in 26%. | The knowledge is in the moves, and nothing we have trained on carries it. |

So the proposal is the third: add the players' moves as a second teacher beside the search, in the kind of
training these networks already had (copying a chosen move), not in place of it.

## What there is to learn from

| Source | Size | Use here |
| --- | --- | --- |
| Tournament first games the matcher follows cleanly | 128 games, 19,359 decisions, 15,197 of them established by the log | Training, validation and exam, split by tournament |
| The same, once the matcher fixes now being built are in | Not known. A rough trial followed 46 more. | Join whichever part their tournament belongs to |
| The followed parts of 340 games that stop | 39,002 decisions | Not used. A path that fails later may have gone wrong earlier. |
| Games 2 and 3 of a match (side decks) | 780 games | Not used. The matcher does not read them yet. |
| The owner's four games against the networks | 11 marked mistakes | Exam only, never trained on. The owner's own moves are not used either: the games stay wholly an exam. |

For scale: one round of the search loop trained each network on 37,013 decisions. The players' training part
below is 9,491. This is a small teacher, and the design is built around finding out cheaply whether it is enough.

**The split is by tournament and is fixed now.** Take the first byte of the SHA-256 of the event code, modulo 4.

| Part | Rule | Clean games today | Decisions |
| --- | --- | ---: | ---: |
| Exam | 0 | 34 | 5,431 |
| Validation | 1 | 29 | 4,437 |
| Training | 2 or 3 | 65 | 9,491 |

A game the matcher recovers later goes where its event code puts it. The exam part is read twice in all, once
at the end of stage 1 and once at the end of stage 2, each time for one fixed network and never to choose
between settings. Choosing is done on the validation part.

Round 7's figures on 88 of these games are already known (57.9% of all established decisions, 45.4% of the
player's own moves). They were taken without training on anything, so they spoil nothing, but they are over all
three parts together and stage 0 takes them again by part.

## Stage 0. Measure and build, no training

1. **The baseline by part.** `agree_batch.py` on all 128 clean games with round 7's three networks, no search:
   the networks' move against the player's, by part and by kind of decision. The 40 newer games have not been
   through it.
2. **A row writer for loaded positions.** At each established decision of a clean game, write what the acting
   player sees, the options, and the option the player took, in the form the trainer reads. Three checks before
   any row is used:
   - *Parity:* the network's probabilities computed from a written row equal the position binary's `rank` at
     the same decision, for every decision of every game.
   - *View only:* the row is the acting seat's view as the play binary encodes it. The log shows both hands to
     the loader; none of that may reach a row. Tested by changing the opponent's hidden cards and requiring the
     same row.
   - *Label:* only decisions whose choice the log establishes (`line`, `only_follows`, `result`) become rows.
     A step a logging habit writes out (`inferred`) never does.
3. **The value head on the players' games (description).** At each of the winner's and loser's decisions, the
   network's estimate, by turn and by the card gap. Does it tell the winner before the last turns? This decides
   whether stage 2 adds the game's result as a target; it trains nothing.
4. **Independent review** of the row writer and its tests before stage 1.

**Stage 0's results on the fixed engine (December 9).**

*Rows.* `player_rows.py` on `batch-g1-v6` with the rebuilt position binary: 174 games taken, none left out,
28,457 decisions, 17,624 candidates, 17,608 rows. By kind: chain prompts 8,436, main-phase decisions 5,927,
card choices 1,387, battle-phase decisions 1,357, effect yes/no 465, Tributes 36. By evidence: line 8,618,
result 8,505, only-follows 485. The writer's five checks pass on that binary, and on every twentieth row
(881 rows of 172 games, three networks) the probabilities computed from the row differ from the binary's
`rank` by at most 1.2 parts in 100,000 and the value by 2 in a million. Rows and `rank` come from one binary
in this run; the earlier run checked one binary's rows against another's ranking.

*The same rows on core revision r7 (December 10).* Written again from `batch-g1-v7` with the position binary
built on the core with the Damage Step sub-steps (`rows-v4`, beside `rows-v3` outside the repository): every
part file is byte for byte the last set's, and the same parity check passes with the same worst differences.
The baseline and the value head's description above therefore stand unchanged. Run the writer's tests with
`EDISON_POSITION_BIN` naming the binary under test: without it the rows come from the tool's own older binary
and `rank` from the loader's, and the parity check fails for that reason alone.

*And on core revision r9 (December 10).* After the owner's ruling on Koa'ki Meiru Drago the core changed once
more; `rows-v5`, written from `batch-g1-v8`, is again byte for byte the same in every part file, and the
parity check passes on the same 881 rows with the same worst differences.

*The baseline by part* (`agree_batch.py`, round 7's three networks, on `batch-g1-v6`; all 174 games read, none
left out; 17,624 decisions, the rows and the 16 choices of several cards). Shares where the networks' top
move is the player's, with 95% ranges from resampling games.

| | Exam (50 games) | Validation (39) | Training (85) | All (174) |
|---|---|---|---|---|
| Every established decision | 57.8 | 56.3 | 59.0 | 58.0 (55.9 to 60.0) |
| **The player's own moves (reading A's ground)** | **45.8** (42.7 to 49.0) | **43.2** (40.4 to 46.3) | **45.0** (42.9 to 47.2) | 44.8 (43.4 to 46.5) |
| The same by a search of 64 | 46.6 | 45.6 | 46.3 | 46.2 |
| The same choosing at random | 27.9 | 27.6 | 28.6 | 28.2 |
| Prompts the player let pass | 68.3 | 68.0 | 71.9 | 70.0 |
| Prompts the player answered by acting | 75.6 | 77.4 | 78.3 | 77.2 |
| Leaves the Main Phase where the player leaves | 25.8 | 24.0 | 25.8 | 25.4 |
| Leaves where the player goes on | 5.9 | 4.3 | 6.6 | 5.9 |
| **Reading B's ground (the two lines above, the first less the second)** | **19.9** | **19.7** | **19.2** | 19.5 |

The three parts stand alike, and where the first 88 games stood before the rule fixes (57.9, 45.4, and 26.4
less 6.0). By kind over all games: main-phase decisions 36.5, battle-phase 68.3, chain prompts 69.6, effect
yes/no 95.1, card choices 56.0, Tributes 86.1. The commonest differences are as before: the networks answer
a prompt the player let pass (2,290 decisions), choose another card (617), and act where the player ends the
turn (314) or goes to the Battle Phase (310). The split by part is computed from the tool's own per-game rows
with its own sums; the tool's summary does not carry it.

*The value head on the players' games* (`value_describe.py`; the 124 training and validation games, 12,438
decisions; the exam part's files not opened). The estimate is the mean of round 7's three value heads at the
acting player's decision. "Separation" is the chance that a winner's decision scores higher than a loser's;
0.5 is no knowledge. It is given for the head and for three things the head is handed: the card gap (the
acting player's hand and field less the opponent's), the Life Point gap, and whether the acting player is the
turn player. Turns left are counted from the last turn in which anything is decided. Ranges are 95%, from
resampling games. "Within games" is the head's separation inside each game where both players decide in the
group, averaged.

| Turns left | Decisions | The head | Card gap | Life Point gap | Turn player | The head within games |
|---|---|---|---|---|---|---|
| The last turn | 1,124 | 0.96 (0.91 to 0.98) | 0.82 (0.72 to 0.90) | 0.90 | 0.88 | 0.91 (48 games) |
| 1 | 1,481 | 0.86 (0.76 to 0.94) | 0.61 (0.49 to 0.71) | 0.80 | 0.26 | 0.85 (63) |
| 2 or 3 | 2,791 | 0.77 (0.67 to 0.86) | 0.69 (0.61 to 0.77) | 0.64 | 0.55 | 0.78 (115) |
| 4 to 6 | 3,072 | 0.71 (0.60 to 0.80) | 0.81 (0.73 to 0.87) | 0.48 | 0.68 | 0.68 (89) |
| 7 or more | 3,970 | 0.57 (0.42 to 0.71) | 0.61 (0.46 to 0.75) | 0.49 | 0.48 | 0.57 (60) |
| All | 12,438 | 0.73 (0.65 to 0.80) | 0.70 (0.62 to 0.77) | 0.61 | 0.55 | 0.74 (124) |

Read with these in mind:

- *The last two turns are mostly arithmetic.* The winner makes 77% of the last turn's decisions and the Life
  Point gap alone separates at 0.90 there. The head is above both, but little of that is judgement.
- *Two or three turns out the head is ahead of every count* (0.77 against 0.69 and 0.64), and it holds inside
  single games (0.78).
- *Four to six turns out the card gap separates better than the head* (0.81 against 0.71; inside single games
  the head is at 0.68). The head is handed the counts the gap is made of, so it is not using them fully.
- *Seven turns or more out neither tells anything.* With winner and loser swapped in a random half of the games
  (400 draws) the head's separation over all decisions is 0.49 on average and reaches from 0.41 to 0.57 by
  chance alone; 0.57 with a range of 0.42 to 0.71 is inside that.
- *The head is optimistic.* Its mean is +0.17; with seven turns or more left it is above zero for the eventual
  winner (0.25) and the loser (0.15) alike.
- By card-gap class the head separates at 0.67 to 0.71, so it does read something the count does not.

So the answer to stage 0's question is partial. The head tells the winner two or three turns before the end
better than counting does; earlier than that it tells less than the card count, and from seven turns out
nothing. Under stage 2's rule this leaves the games' results as a target open rather than ruled out, to be
settled when stage 2's rule is written. Limits: these are the games the matcher could follow, 121 of the 124
end by a concession, and decisions of different games are pooled (the within-games column guards that).

The tool was read by a second reviewer, who found its arithmetic, the winner, the seats and the card counts
right, and four ways the first version's figures misled: a share of "signs called right" that followed who
acts more than what the head knows, the same in a game-by-game table, turns counted from a last turn in which
nothing was played (25 games), and a control drawn once. All four are changed and the figures above are the
second run's; the reviewer's own recounts agree with them.

## Stage 1. The players' moves as a second teacher

For each round-7 network (1702, 1703, 1704), two copies are trained from it with the search loop's settings
(rate 3e-4, four epochs, the value head held to the start's). The loop's trainers are frozen files, so this is a
new trainer beside them that reads their rows and adds the player rows.

- **Twin:** trained on the search rows of every round kept so far (the round-8 comparison found that better
  than one round's rows) and nothing else.
- **Pupil:** the same rows and the same steps, plus the training part's player rows. At a player row the
  target is the start network's own distribution with a share *s* of its weight moved onto the player's move.
  A player row weighs *w* times a search row.

The twin is what makes the reading mean anything: both copies get the same extra training, so a difference is
the player rows'.

**Settled before any training, from the row writer's review (December 9).**

- *Copies of one card.* Where the player's option is one of several copies of a card in one place, which copy
  the script took is arbitrary. The target at a player row is the group of such options, with the moved weight
  shared among them, and a pupil's move counts as the player's when it is any option of the group.
- *Prompts let pass.* 41% of rows are prompts the player let pass. Dueling Book never showed the player such a
  prompt; the row says only that the player did nothing there. They are kept as rows at the same weight,
  because answering where a player would not is the commonest difference of all, and reading A stays on the
  player's own moves so that they cannot carry it.
- *Several cards chosen at once.* Twelve rows choose more than one card and the order of the picks is the
  matcher's, not the player's. They are not rows.
- *Unknown cards.* 38% of rows show a card the networks read as the unknown row. They are kept, as said under
  the risks.
- *Copies in different states (added with the rows of the fixed engine).* In 13 of the 17,608 rows the player's
  option shares its group with a copy that differs in more than its zone: one of two Swap Frogs, Dupe Frogs,
  Rykos, Dark Grephers or Armor Masters. There the log's zone tells the copies apart, so the target is the player's own option and not the group. The rows mark them (`chosen_shared` 2).
- *Yes/no prompts.* 90 decisions are the engine's plain yes/no prompt (Ryko's destruction, and since the rule
  fixes Mega Hamster's Summon at resolution); about 75 of them are established by the log. The row writer and
  `agree_batch.py` take `review.py`'s kinds, which do not include that prompt, so they are not rows. Left as
  it is: under half a percent of the rows, and adding the kind would change what the earlier readings counted.

The figures above are of the first 128 games; on the 174 games of the fixed engine, 44% of rows are prompts let
pass, 36% show an unknown card, and 16 decisions choosing several cards are dropped.

**Settings.** Four are tried: *s* of 0.5 and 1.0, *w* of 1 and 4. The one with the highest share of the
player's own moves on the validation part, averaged over the three networks, is kept. If none beats the twin
there by two points, stage 1 ends as "Not learned" and the exam part is not read.

**Reading, written before any training.** The kept setting's three pupils against their three twins.

- **A, the players' moves.** On the exam part, at the player's own moves (not prompts): how often the pupil's
  top move is the player's, less the same for its twin. Range by resampling whole games.
- **B, knowing when to stop.** On the exam part's main-phase decisions: the share where the network would leave
  the Main Phase where the player leaves, less the share where it would leave and the player goes on. Round 7
  stands near 20 points (26.4% less 6.0% on the 88 games). Pupil less twin. This is what separates learning
  when to stop from simply stopping more.
- **C, strength.** Pupil against its twin, 420 ordered pairs of the 21 lists, both seats, four blocks of seeds,
  3,360 games a network and 10,080 pooled, both sides playing their top choice with the repeat guard.

| Verdict | Rule |
| --- | --- |
| **Learned** | A at least 5 points with its lower end above 0, B at least 5 points with its lower end above 0, and C at least 49% with its lower end above 48% |
| **Learned at a cost** | A and B as above, C below that. The owner decides, because games between these networks are a poor measure of this habit. |
| **Not learned** | Anything else |

Read alongside and not part of the verdict: the owner's 11 marked positions (how many each pupil and twin
gets right; eleven is too few for a range), the six waste meters on pupil against twin, and the agreement on the
training part (if it is far above the exam part, the pupil has memorised games).

**Then the owner plays a pupil on the board.** That is the test that counts, and the only one against a
person. Two or three games tell more than any figure above.

## Stage 2. The loop, with the players kept in it

Only after "Learned", or "Learned at a cost" with the owner's yes. The search loop goes on from the pupils,
each round trained on every round's search rows and the player rows. The question is whether the habit
survives: the search is the stronger teacher by weight of rows, and it does not value stopping. After each
round A and B are read on the validation part; after the last round the exam part is read the second and last
time, and strength is read against round 7. Its rule is written when stage 1's result is known, before any
round is run.

If stage 0 shows the value head cannot tell the winner of the players' games until the end, stage 2 also
trains it on those games' results. That is a second change and gets its own twin.

## What this leaves out, and why

- **Results of the players' games as the main target.** 128 results are far too few to learn a value from.
- **The followed parts of unfinished games.** Twice the decisions, but their labels are not safe. They become
  usable game by game as the matcher follows more to the end.
- **Search at the players' positions as the teacher.** Measured: it does not prefer the players' stop.
- **A second exploiter attempt with gentler training.** It would answer whether the networks are exploitable.
  It would not make them stronger against a person.

## Risks and limits

- **Sixty-five training games.** The pupil may learn those games and nothing general. The twin, the validation
  part and the exam part are there to show it; the likeliest honest outcome is a small gain or none.
- **Stopping more, not stopping well.** Guarded by B.
- **The players' cards.** The networks know every card of both lists in 134 of 490 matches; the rest read as
  the unknown row. The earlier agreement figures showed no difference with such cards present, and rows with
  them are kept.
- **The labels.** Tournament players err, and a label is only as good as the matcher. Its last two sets of
  fixes were recounted by me and not read by a second reviewer.
- **First games only.** Nothing here teaches play after siding.
- **Strength against people is not measured** by any game between networks. Only the owner's board games do.
- **One training per setting per network.**

## Privacy and hidden information

- Rows, and everything derived from a log, stay outside the repository with the logs. Nothing committed names a
  player; games are named by event code and match number.
- A row holds the acting seat's view only. At play time nothing changes: the pupil is a network like the
  others and reads what the play binary shows it.

## The owner's part

- Say whether to start stage 0.
- After stage 1, play two or three board games against a pupil and mark mistakes as before.
- Optionally, grade a sheet of exam-part positions where pupil and twin differ, with the player's move as the
  key in hand.

## Seeds and cost

Seeds 109000000 to 109999999, held for the league's second stage, which was not earned, are taken for this
design: 109000000 onward for stage 1's strength games in four blocks of 10,000, 109500000 onward for the
meters' games, 109900000 onward for tool tests. Training reads rows and uses no game seeds.

Stage 0 is mostly building: the row writer, its three checks and its review, about a day of work, and an hour
or two of machine time for the baseline. Stage 1's twelve pupils and three twins train in minutes each on the
graphics card; its reading is 10,080 strength games and the meters' games, under an hour. Nothing needs to be downloaded or bought.
