# Learning from the players' games: design

**Status: design, written December 9, 2026 at the owner's request, who said to start stage 0 the same day.
Stage 0's row writer is built, reviewed independently and fixed (`tools/edison/players/`): 11,713 rows from the
128 clean games, the same probabilities as the engine's own ranking to five parts in a million, no row changed
by the opponent's hidden cards. The matcher's fixes have since raised the clean games to 174 (exam 50,
validation 40, training 84 by the same split; 8,612, 6,997 and 12,736 decisions before the row writer's
filters), on the engine before the card-rulings fixes. The baseline and the value head's description wait for
the batch to be run again on the fixed engine, after which the rows are written again.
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
