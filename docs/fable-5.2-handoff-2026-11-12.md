# Fable 5.2 handoff: Edison-format AI, technical lead

**Superseded on December 12, 2026, by [the Astra handoff](astra-handoff-2026-12-12.md).** This file stays as the
dated record of November 12 to December 10.

Prepared November 12, 2026, by the Opus 5.5 lead session, for Claude Fable 5.2. It replaces
[the Opus 5.5 handoff](opus-5.5-handoff-2026-11-04.md) as the starting point. That file still holds the simulator invariants
and the early experiment history.

## Your role

You are now the technical lead. This codebase is yours: what it's for and how it's built are your call, and you'll keep
building on it. The owner supervises. They set goals, settle rulings that only a player can settle, and approve pushes.
They prefer that you carry authorized work through to a concrete result rather than ask at each step.

The goal is three tools for the Edison format (the March 2010 list), in this order, because each depends on the one before:

1. a **play engine** that ranks legal actions by win probability against a belief about hidden cards;
2. a **deck builder** that proposes legal decks ranked against an expected metagame;
3. a **side-deck advisor** for games 2 and 3.

[The roadmap](edison-roadmap.md) holds the milestones (M0 to M6) and the decisions taken so far. Read it first.

## Where things stand

**Update, November 16, 2026.** M3 Stage B is done and met, so M3's exit is met; the report is
[edison-heldout.md](edison-heldout.md#stage-b-lists-with-cards-no-training-list-plays). Retraining for unknown cards
was not shown to help. `edison` was pushed to `origin/edison` at `90d8a69` on November 16 with the owner's approval.
The Stage B search check ran too (+30.5 points over the bare network); `edison_search` now loads code list v2 with
`--code-list v2`, and the r5 binary is `1ab4aac9`. M4 started on November 17: evidence and plan are in
[edison-deckbuilder.md](edison-deckbuilder.md), and it builds on the retrained networks.

**Update, November 26, 2026.** M4's exit is met for stage 1 by its [frozen protocol](edison-m4-protocol.md): on 13
untouched training lists the builder repaired planted damage (+10.0 points), ended above the originals (+6.5) and
improved undamaged lists (+7.0) with every deck legal; the report is in
[edison-deckbuilder.md](edison-deckbuilder.md#the-exit-test-met-november-26-2026). The built lists suit these weak
pilots and are not shown to be better for a person. Stage 2 of the builder (cards outside the 225 the networks know)
and M5 both need a wider pilot, which is the next piece of work.

**Update, December 2, 2026.** The owner asked whether training the networks on search results is worth building
into a loop. The pilot's verdict by its predeclared rule is NO_GO: 53.1% (51.5 to 54.6) against the parent networks
without search, bar 55%, with a real gain of +3.7 points against the other networks. Report, diagnosis and what a
second attempt would change are in [edison-distill.md](edison-distill.md); a second attempt is the owner's decision
and needs new final seeds (this one used 93000000 to 93999999). The wider pilot is still the next piece of roadmap
work.

**Update, December 3, 2026.** The owner asked for the second attempt; it is in
[edison-distill2.md](edison-distill2.md). No change to the labels, the target or the training lifted one round above
about 3.5 points, so no final block was played and the NO_GO stands (seeds 94500000 onward are unread). A second
round of labels from the improved networks, development only, "adds" by its predeclared reading: +1.9 points against
the starting networks, 51.2% against round one, +0.8 over a control given more old labels, the last by a hair. Search
still beats the network it uses in 78% of games. A loop pilot (several cheap rounds, its own rule, a final block on a
new seed range, 95000000 onward) has not been started and is the owner's decision. The search binary now records each
compared option's lead; label games use `build/forward_model/edison_search_cand`, evaluation games the pinned binary.

**Loop pilot, started December 3, 2026.** The owner approved it. Its rule is frozen in
[edison-distill3-rule.md](edison-distill3-rule.md): five more rounds (3 to 7) from the round-two networks, no game
without search on the way, then one final block on seeds 95500000 onward. The tool is
`tools/edison/distill/distill3.py`; `loop` takes up where it stopped, and `final` then `verdict` are run once after
round 7 is trained. Outputs are in `/home/mada/ygo-agent/build/edison-distill3-2026-12-03/`.

**Loop pilot finished, December 3, 2026: GO.** Report in [edison-distill3.md](edison-distill3.md). Round 7 beats
round 2 by 54.8% and stands at 59.7% against the sealed networks; the gain holds against the other sealed networks
(+9.2 points, an after-verdict check). The per-round step is shrinking and the search's margin over its network is
not. The rule file and `distill3.py` are frozen: do not edit them, or `verdict` will refuse to read the final block.
Round 7's networks are `build/edison-distill3-2026-12-03/train/round-7-<optimizer>/kept` (`n44…` as native files in
`native/final`). Seeds 95000000 to 95999999 are spent; a longer loop needs a new range (96000000 onward) and its own
rule. Nothing is running. The next decision is the owner's: run the loop longer as it is, or first test changes
meant to stop the step shrinking (earlier rounds' labels kept, the value head trained, more labels a round).

**December 7 and 8, 2026.** The owner decided: test training changes first, then widen the cards the networks know
(225 now; the corpus's placed lists play 581); build a position loader alongside; the owner reviews positions as the
Edison expert.

- **Round-8 comparison: done.** [edison-distill4.md](edison-distill4.md). Training each round on the rows of every
  round so far is better than the pilot's recipe by the reading stated beforehand (51.5% against round 7, where the
  pilot's recipe gives 50.4%); two rounds' rows and a trained value head show no clear difference. A longer loop
  should keep every round's rows. Outputs in `/home/mada/ygo-agent/build/edison-distill4-2026-12-07/`; seeds
  96000000 to 96999999 are spent.
- **Position loader and matcher: work, reviewed, fixed.** [edison-position-loader.md](edison-position-loader.md),
  `tools/edison/position/`. Seeds 98000000 to 98099999 are its own. `match_log.py` turns a Dueling Book replay log
  into a loader script and says, decision by decision, how the log establishes the choice; only games "followed,
  life points equal throughout" and only established decisions are used. On our own games it follows 185 of 240;
  of the archive's 486 first games with both lists published, 88 (`batch-g1-v2` under the directory below), and 39
  more since December 9 with four logging habits the owner named written out (`shortcut-try/final2`; the decisions
  such a reading implies are labelled `inferred` and never count as the player's move). All 486 were then run
  with the habits (`batch-g1-v3`): 128 clean, the other 262 giving one game, so the habits are spent. The 340 not
  followed are followed for a median of 60% of their turns and hold 39,002 decisions in those parts. A diagnosis
  of why they stop is in the loader document (most classified stops are the reader's and the matcher's own
  bugs; fixes are being built), with the owner's rulings of December 9. **Next design, at the owner's word:**
  [edison-players-design.md](edison-players-design.md), the players' moves as a second teacher beside the search
  (split by tournament fixed; stage 0 started at the owner's word: a row writer is being built; nothing
  trained). Royal Oppression, Set, can be flipped and used in one step against an effect that Special Summons, and
  not against a Summon that starts no chain (Cyber Dragon, a Synchro Summon), where the Edison rulings and the
  owner say it can: tried in the engine. A card-script change, not made, the owner's decision.
  **Card rulings audit (December 9, at the owner's request):** [edison-card-rulings-audit.md](edison-card-rulings-audit.md).
  All 222 cards the networks know were read against edisonformat.net's Edison rulings and the suspected points
  played out in the engine: 29 differences with the owner's five rulings (a thirtieth, the Gladiator Beast
  tag-out under Skill Drain, was the audit test's mistake). The owner said to fix them: 22
  script overrides in `historical_scripts.h` (conformance tests 500 to 561) are reviewed and merged on the local
  branch; the merged engine passes the certification, 619 of 619, built in worktree `rulings-fix-b`. Three need
  the core and are known failures D13 to D15, the owner's decision. The position binary
  (`build/forward_model/edison_position`) is rebuilt on the fixed engine and the matcher's batch run again on it
  (`batch-g1-v6`: 174 of 486 clean, as before the fixes). Still on the old rules: the search binaries and the
  board's binary; the board server needs a rebuild and a restart to play with the fixes, the owner's call. The
  owner ruled Shrink on a 2100 Laquari gives 900.
  Stage 0 of the players design (`tools/edison/players/`, `docs/edison-players-design.md`): the row writer is
  built and reviewed, 17,608 rows are written from the 174 games (`build/edison-players/rows-v3`, outside the
  repository), and the value head is described (`value_describe.py`): it tells the winner two or three turns
  before the end better than counting cards, earlier not. The baseline by part (`agree_batch.py`, output
  `build/edison-position/agree-g1-v6/round7`): round 7's top move is the player's own move in 45.8% of the exam
  part, 43.2% of validation and 45.0% of training. Stage 0 is done; stage 1 (training) is not started.
  The three core-only differences were traced, on the owner's pointer, to Edison's seven Damage Step sub-steps:
  the core merged sub-steps 5 and 6 (`docs/edison-card-rulings-audit.md`). On the owner's yes the core has a new
  revision, r7 (`edison_hardening = "r7"`, package `46d46886...`): sub-step 5 is a silent window of its own,
  D13 to D15 are fixed, the certification passes 622 of 622. The position binary is rebuilt on r7 and the
  batch and the players' rows made again (`batch-g1-v7`, `rows-v4`): byte-identical clean games and rows. The
  certified module, the search binaries and the board's binary are still revision r5; the play and
  forward-model build scripts expect r5. On December 10 the owner ruled that a battle-destroyed Koa'ki
  Meiru Drago does not stop Tragoedia (an archive game plays it so), against the site: D14 is withdrawn and
  the core is revision r9 (`f57cb16e...`), which marks the loser before sub-step 5 as r5 did; certification
  622 of 622. The position binary, the batch and the rows are made again on r9
  (`batch-g1-v8`, `rows-v5`): the Drago game follows again, everything else is byte-identical. The owner ruled that Marshmallon destroyed by Red Dragon Archfiend's effect still inflicts 1000.
  Open with the owner: Snowman Eater after Ehren, and Wall of Illusion against Archfiend.
  `review.py` makes "what's the play?" positions from a clean game. `agree_batch.py` asks, over those clean games
  and with search seeds 105000000 to 105999999, how often the networks' move is the player's; its outputs are
  under `agree-g1-v2/` beside the batch. **Result:** over 8,446 established decisions the round-7 networks' move
  is the player's in 57.9%, and in 45.4% of the player's own moves (28.2% by chance). They agree where the player
  acts and not where the player stops: of 1,073 main-phase decisions where the player ends the turn or goes to
  the Battle Phase the networks would go on in 790. The search at budget 64 is no nearer. Round 8's networks give
  the same figures, and so do the wide networks with their new rows taught (+0.12 points of probability on the
  player's move, 0.03 to 0.23, where a list holds a newly known card). This is the owner's grading of one game,
  haste, over 88 games. Human logs
  and decklists, supplied by the owner on December 8 as exports of 707 matches from 87 tournaments, are kept
  outside the repository under `/home/mada/ygo-agent/build/edison-position/human-logs/`: `raw/` as supplied, with
  names; `matches/<EVENT>/<NN>/` as written by `import_exports.py`, players named A and B. Never commit either, and
  do not collect replays past Dueling Book's verification step. The owner has the first 20 positions (game 1 of
  the IMNCS06 final) and on December 8 chose to grade only the ten where the networks differ from the player,
  with the key in hand. The archive rerun with the fixed matcher writes to `batch-g1-v2/` there.
- **A deck-testing tool** is at `tools/edison/deckbuilder/try_list.py` (seeds 97000000 onward).
- **Wider pilot: first round played.** [edison-wide-pilot.md](edison-wide-pilot.md), `tools/edison/wide/`. The
  owner said on December 8 to add about 80 cards. They are chosen from the archive (`cards.json`), with 51 corpus
  lists added to the 21 training lists (`lists.json`); 116 cards become known. The frozen files are not edited: the
  wide map and registry are switched on from outside (`run.py`). One round of labels and training on the wider
  lists: against a twin that reads the added cards as unknown the wide networks score 50.05% (49.72 to 50.36), so
  that knowing the cards helps is not shown; on the old lists they step 50.96% against their start, so those are
  not harmed. After the round a new card's row is still about 0.2 from the unknown row, where known cards sit 4
  apart. Seeds 99000000 to 99999999 are spent. Outputs in `/home/mada/ygo-agent/build/edison-wide-2026-12-08/`.
  Three looks followed, each designed before its games. Blanking half the known rows costs a network about ten
  points, so a learned row is worth a great deal. No start built from a card's printed features beats starting a
  new row as the unknown row. League self-play that changes only chosen rows (`rows_train.py`) won back 70% of
  that loss in 640 rounds at the learner's own rate. The 116 new rows of the three widened start networks were
  taught that way (1,920 rounds, seed bases 102000000, 102300000, 102600000; outputs in
  `rows-train/new-170{2,3,4}`) and read by `rows_new_eval.py` against their twins on seeds 104000000 onward. By
  the reading stated beforehand the rows are taught: 51.09% (50.65 to 51.52) at round 1,920, the old lists' games
  unchanged. The gain is small and did not grow after round 1,280 (51.28%), and the networks still score 41%
  piloting an added list against an old one: the rest of the network has not learned those decks. The round-1,920
  snapshots (`snap-1920/kept`) are the wide line's start for its next round of labels.
- **The larger search does not prefer the players' stop (December 8).** 512 playouts over every option at the
  2,925 main-phase decisions of the 88 games: where the player leaves the Main Phase and the networks would go
  on, the search's estimate of the player's move less the networks' is +0.19 points (−0.48 to +0.88), not shown
  by the rule written beforehand. Search labels will not teach stopping, and win rate between these networks
  does not see the habit the owner graded as mistakes. One lead found by looking: where the networks would
  Special Summon and the player stops, the search sides with the player by 2.09 points (0.85 to 3.45). Result in
  the loader doc; totals in `tests/edison/reports/position-2026-12-08/agree-round7-main-b512.json`.
- **A board for the owner to play the networks (December 8).** `tools/edison/play/` ([report](edison-play-board.md)):
  `board.py` serves a page on localhost where a person plays a registry list against round 7's networks, alone or
  with a search. The person is shown only what their seat may know (the binary's `view`, by the forward model's
  public memory), and each game is recorded as a loader script with every decision of both seats, under
  `build/edison-play/games/`. Tested on games between the networks (60 games, both seats' views held against each
  other; the server played through HTTP with every page state checked; every record replays in the loader) and
  reviewed independently, whose main finding, that the page could tell when the networks were asked to respond, is
  fixed. The owner's first game (won on turn 5) marked two plain mistakes, confirmed in the record: Mind Control
  spent for nothing, and 4,000 Life Points paid to Royal Oppression against a Treeborn Frog that can try again. The
  networks hold both near even and the search does not settle them. It also showed the repeat guard forcing an
  activation where the networks had passed (2.0% of decisions between the networks); the board now passes again
  there, and the guard elsewhere is unchanged and its cost unmeasured. After four games (all won by the
  owner, eleven marked mistakes, all confirmed) the owner's reading is that the networks lose card advantage: in the
  records the gap opens by about a card a turn, while against each other the networks keep cards at nearly a
  tournament player's rate. Games between these networks cannot see it. The fourth game (December 9) added a card
  kept back where it mattered: Royal Oppression left face-down while Substitoad built a two Dupe Frog lock, and a
  replay with it face-up shows the networks still passing (0.35 to 0.39); they were then offered no attack for the
  rest of the game. The owner also found that the End Phase hand-size discard is
  random in this environment, for both seats and in all training: the board now lets the person choose theirs
  (`discard_choice`, off by default everywhere else); the networks have never made that choice. The owner offered to play
  Frog Monarch against it; their games and notes are the next evidence on the stopping habit.
- **A design for learning from results against an exploiter (December 9, nothing run).** The owner asked whether
  to build the networks as AlphaGo Zero was built. [The design](edison-league-design.md): the loop already copies a
  search; what it lacks is an estimate trained on results and an opponent that punishes waste, since against each
  other a wasted card costs nothing. Three stages, each with its reading written first: exploiters against round 7
  (about a day), a league round, then the search as teacher again. The owner's marked positions and a set of waste
  meters are the exam and are never trained on. Read the same day: the value head registers two of the fourth
  game's wasted cards after the fact while the choices play them, and a search of 512 playouts finds the Royal
  Oppression flip and avoids the Typhoon but cannot tell the Book of Moon. **Stage 1 was played the same day and
  reads "Neither":** three exploiters, 61,440 games each by the learner's own training against a frozen round-7
  network, ended 3.5 points weaker than their start against the target (46.5%, 45.6 to 47.4) and 3.3 weaker
  against the other networks. So the learner's training on results loses ground from these networks, and stage 2,
  which uses it, is not earned. It is not evidence that the networks are hard to exploit. Tools:
  `tools/edison/league/` (`exploit_train.py`, `exploit_eval.py`, `waste_meters.py`, each tested and reviewed
  independently). The waste meters count the owner's kinds of mistake in any game and are kept as an exam.
- **Next:** stopping has to be learned from the players' games themselves or judged by the owner, not by
  self-play. Design, before any run, a term fitted to the players' moves in cleanly followed games, read on
  games held out, with the Special Summon lead as a stated second reading. It needs more followed games: 358 of
  486 first games stop on the matcher's budget, and games after the first are not tried yet. The wide line's
  next round of labels no longer waits on this question (labels neither teach nor unteach stopping); its taught
  networks are kept (`rows-train/new-170{2,3,4}/snap-1920`).
  Harden `review.py` against the four leak cases its second review listed before it is used on other games. The
  owner's grades of the ten disagreements are in `docs/edison-position-loader.md`.

The rest of this section is as written on November 12.

- **Branch:** `edison` at `e21b7cd`. It was pushed to `origin/edison` (the owner's fork on GitHub) on November 11. The
  working tree is clean apart from the untracked `.claude/`. `main` is the upstream project; do not build on it.
- **Nothing is running.** No experiment or review is waiting to be resumed.
- **Milestones:**
  - M0 (evidence) and M1 (a network that beats the heuristic) are done.
  - M2 (search beats the same network without search) is met: 80.3% on fresh seeds.
  - M3 Stage A (held-out builds of known cards) is met: 80.6% piloting 488 builds that no network trained on.
  - M3 Stage B (lists with cards that no training list plays) had not started on November 12. It was met on
    November 16: 75.6% piloting 747 builds, against 75.4% for M1's networks without retraining. M4 to M6 have not started.
- **The certified build:**
  - The engine is ygopro-core `f9692965` with two patches, early trigger and hardening revision **r5**.
  - Production module `d1f1f701...`, rules binary `edison_rules` `29ca41fd...`, and conformance binary `8a3a107b...`.
  - Certification passes **619 of 619** cases and replays identically. The hashes are recorded in
    `tests/edison/reports/gold-sarcophagus-2026-11-11/hashes.json`.
- **The last two pieces of work** were engine crash fixes found by the M3 corpus soak:
  - The Dark Panther copy fix (r3) is in [edison-dark-panther.md](edison-dark-panther.md).
  - The Gold Sarcophagus fix (r5), for a pointer to a deleted effect, is in [edison-gold-sarcophagus.md](edison-gold-sarcophagus.md).
  - Both reports end with what they don't cover.

All strength numbers so far are against a weak rule-based heuristic, with the opposing list given to the search, on deck
lists from one site's events. They are not human or tournament strength. Keep saying so in reports.

## Next task: M3 Stage B

**Done on November 16, 2026**, search check included. This section is kept as the brief it was.

Stage B asks whether the networks can play cards they never trained on. The outline is in
[the Stage A protocol](edison-m3-protocol.md#stage-b-outline), and [the Stage A report](edison-heldout.md)
listed what it needs. In order:

1. **Rebuild the search binary on r5.** Run `tools/edison/forward_model/build.sh edison_search`. The script refuses any core
   other than the certified r5 library. The binary that M2 and Stage A used (`167be8aa...`) was built on r2 and stays the
   record for those runs.
2. **Write the Stage B protocol and freeze it before any training.** Use the M2 and Stage A pattern: the protocol and the runner are hashed
   into a manifest that sits alone on the commit it names. The outline fixes these parts:
   - **Code list v2:** the whole legal pool. Its first 509 lines are v1's, so the v1 checkpoints load with rows added.
   - **The unknown-identity row:** one reserved row stands for a card the network does not know. A constant mask sends every
     card that no training list plays to that row. Training replaces known identities with it at a fixed rate, so the
     network learns to play from printed features.
   - **The native forward pass** in `tools/edison/search/edison_net.h` must apply the same mask.
   - **Training:** the M1 trainer and budget (round 2560 on the 21 training lists) with three optimizers, 1702, 1703 and 1704.
   - **The held-out set:** legal corpus lists that are not training lists and have at least one Main or Extra card that no
     training list plays.
3. **Get the code reviewed before the long run.** The code list, the mask, observation encoding and the native
   forward pass are interface code. That is the class where the Deck-label defect hid behind hundreds of passing tests.
   Build a differential that compares what the policy sees with what the engine offers, and run it on the old build too.
   A check that passes on both builds proves nothing.
4. **Train, evaluate on fresh predeclared seeds, and recount** the verdict with separate code before reporting it.

The protocol is your design. These are starting points, not constraints. If the evidence points somewhere else,
for example a learned belief or a tougher opponent before Stage B, make the case in a report and change the plan.

## Subagents, models and effort

The owner set three limits for you:

- **Use fewer than 5 subagents.** Run at most 4 Claude subagents at a time. Most tasks need none or one. Don't use the
  Workflow tool: one workflow can start more agents than that limit allows.
- **Choose the model and effort level for each subagent.** Set both explicitly on every Agent call. The owner asked for
  this, so it overrides the Agent tool's default of leaving effort unset.
- **Use Sol only for code review, and only when necessary.** The owner has little Sol usage. See the next section.

A subagent starts with no context, so it costs a full read of everything it needs, and you see only its summary. Use one
when the work can run in parallel with yours, or when you want a reading of code that isn't anchored on your own
conclusion. Don't use one to wait on a long job: run the job with background Bash and you are told when it ends.

Prices per million input and output tokens (from the Claude API reference, November 2026):

| Agent `model` | Model | Input | Output | Relative cost |
| --- | --- | ---: | ---: | ---: |
| `fable` | Fable 5.2 | $8.00 | $40.00 | 80× |
| `opus` | Opus 5.5 | $4.00 | $20.00 | 40× |
| `sonnet` | Sonnet 5.5 | $2.00 | $10.00 | 20× |
| `haiku` | Haiku 5.5 | $0.10 | $0.50 | 1× |

Higher effort means more thinking and more tool calls, so it multiplies cost within a model. Recommended defaults for this
project:

| Task | Model | Effort | Reason |
| --- | --- | --- | --- |
| Find code, files or facts across the repository (read-only, `Explore` agent) | `haiku` | `low` | Locating, not judging |
| Check a report's numbers against its JSON evidence | `sonnet` | `low` | Mechanical, but numbers must be exact |
| Write a well-specified script, fixture or analysis tool in `tools/edison/` | `sonnet` | `medium` | The spec carries the hard part |
| Independent recount of a frozen test, with separate code | `sonnet` | `high` | Well specified, correctness critical |
| Look up and paraphrase rulings (edisonformat.com and similar) | `sonnet` | `medium` | Reading and summarizing |
| Independent review of engine, interface, privacy or search code | `opus` | `high` | Claude reviewers found the r4 crash and the test 090D bug; another model reads differently from you |
| The same review when the change touches object lifetimes or pointers in the core | `opus` | `xhigh` | Those bugs only show in rare legal games |
| An engine or rules fix in its own worktree, while you do other work | `opus` | `high` | Hard, but reviewable afterwards |
| Protocol design, statistics, choosing the next milestone step | yourself | `high` | Judgment you own |
| Work no other model has managed, after a failed attempt | `fable` | `high` | Only when the price is earned |

For your own turns, `high` is the right default. Use `medium` for routine bookkeeping, docs and small edits. Use `xhigh`
only for hard engine debugging where `high` has stalled. Change any row when you measure a better choice, and record it here.

**Briefing a subagent:**
- Give a reviewer the code and the question, not your conclusion.
- Tell every worktree agent:
  - to use `xmake -P <worktree>` (a bare `xmake` acts on the main checkout);
  - to report its base commit;
  - to set up the ignored files (see the environment section).
- Subagents don't commit. You review their work and commit it yourself, staging explicit paths.

## Sol (gpt-6.1-sol)

Sol is an OpenAI model reached through the Codex CLI. Its usage comes from the owner's ChatGPT account and runs out.

**When Sol is necessary.** All three must hold:
- the change alters the certified build (a core patch, `ygopro.h`, the observation or action interface), or it alters
  privacy-bearing code, meaning what the policy or the search can see;
- a Claude reviewer has already reviewed it, and you have fixed what that review found;
- its result will carry a milestone claim or a long training run.

The Stage B interface change meets this bar. Docs, analysis scripts, test-only changes, recounts and reverts don't.
Use a Claude subagent for those.

**What has worked.** Sol has found real defects. In the r5 review it found two test gaps; each let a broken fix pass the
suite, and tests 090E and 090F now cover them. It has also reported cases that no legal game can reach.
- Verify each finding yourself, and sort the findings by whether a legal game reaches them.
- Set a stopping rule in the brief, so a review doesn't run on through unreachable cases.

**How to run it:**
- The commands are in the project memory note `sol-codex-cli.md`. In short, Codex runs on Windows through `cmd.exe`,
  with the prompt on stdin. Give Sol its own worktree, and never resume a thread while a turn is running.
- Point Sol at the sections it needs, not whole reports. That saves usage, and it avoids a content filter: one brief that
  asked Sol to break a fix with a memory checker, with use-after-free traces, was stopped as a security risk. Frame engine
  reviews as rules-engine correctness, and leave memory-checker work to a Claude reviewer.
- A run that ends with "You've hit your usage limit ... try again at <time>" is the account limit, not a review result.
  Resume the same thread after that time with a short prompt. Don't buy credits.

## Approvals

You may do these without asking:
- commit reviewed checkpoints to `edison` and merge your own branches into it locally;
- build, run certification, soaks, training and evaluations;
- create worktrees and branches;
- start Claude subagents within the limits above, and Sol reviews that meet the bar above.

Ask the owner first for:
- pushing or opening a pull request;
- any download or install, apart from GPU packages in the separate `.venv-gpu`, which are approved;
- contacting Format Library, Dueling Book or anyone else.

Never buy usage credits.

Two decisions belong to the owner and are settled: rulings D1 (Caius takes Chain Link 1) and D4 (Ignition priority
survives a declined trigger). Don't raise them again. New rulings conflicts go to the owner, with the sources side by side.

## Rules that protect the results

Each of these rules exists because breaking it would make a result wrong or would expose private data.

- **Hidden information.** At play time nothing may read hidden state: `oppo_info=False`, and there is no privileged core query. Search
  may only sample hidden cards from what the acting player could know.
- **Seeds.** Predeclare final-test seed blocks and never tune on a consumed block. The used blocks are listed in each study
  report.
- **Honest reporting.** Report failed trials and variation, and never drop a run to improve an average. Bounded certification
  is not complete rules correctness, and fixed-deck win rates are not tournament strength.
- **Rule 5 controls.** Keep Rule 5 comparison behavior. When you fix an Edison ruling, add a control on the stock scripts.
- **Engine changes.** Report a defect first, then fix it with its own tests and a review. Bump the `edison_hardening`
  revision string whenever the patch changes. Run the rules suite itself under the address sanitizer: in the r5 work,
  a test read freed memory. When you clear or null an engine pointer, check every place that dereferences it.
- **Player privacy.** Committed data carries no player name, handle or id from the corpus. Run
  `tools/edison/corpus/privacy_check.py` on the files you commit. The raw responses it reads hold player names, so they
  are not committed. They are only in `.claude/worktrees/m3-corpus/build/edison-corpus/raw`, so pass that path with
  `--raw`. On thousands of files the check is too slow, because it runs one regex per name per file. Before the November
  11 push, a version of the same check that indexes words took 3 seconds. Making that the committed version is a good
  small task.
- **Sources.** Don't scrape Dueling Book replay contents: they sit behind a token, and the known scraper solves a CAPTCHA.
  Paraphrase rulings and commentary; don't republish transcripts or video.
- **Analysis code location.** Put evaluation code that changes no runtime behavior in `tools/edison/`, not `tests/edison/`. Certification
  fingerprints the Python files directly under `tests/edison/`.

## Known open issues

- **A Field-type gap in test 090.** No test covers a deleted effect that lacks the Field type bit. One broken version of the r5 fix still
  passes the suite because of it, and no traced legal duel contained such an effect.
- **Script-held effect references.** Lua scripts that keep their own reference to an effect still outlive its deletion. This
  predates r5.
- **An unchecked Dark Panther ruling.** No one has checked against a ruling the case where a Dark Panther target changes control before the copy resolves.
- **`resp_buf_[128]` in `ygopro.h`.** It is shorter than the 512 bytes that `set_responseb` copies. The core uses only the
  counted bytes.
- **Open M2 search issues:**
  - There is no belief over hidden cards: they are dealt uniformly.
  - The search is told the opposing list.
  - Every opponent is one of three networks from one training method.
  - Smaller items: no native fall-back flag in the search log, a load-order channel to remove with a seeded shuffle, and a
    privacy test for equal-view pairs with different private choices.
- **Real external positions.** No way exists to load a position from a real game. This blocks the commentated
  position suite and M6.
- **Rules conformance defects.** The ones still open are recorded in `tests/edison/conformance/known_failures.json`.

## Environment

- **Checkout.** `/home/mada/ygo-agent` in WSL Ubuntu 22.04. Use `.venv/bin/python`. GPU training uses `.venv-gpu`, with the
  actors in `.venv`.
- **Machine.** 16 threads, 30 GB of RAM and an RTX 5090. The owner uses it for other heavy work. When they ask you to pause,
  stop every Edison process, including your own Codex process tree but never the Codex desktop app. When they say to
  continue while they use the PC, run at most 4 workers under `nice -n 19`.
- **xmake.**
  - It hangs silently while it tries the network. Prefix builds with a dead proxy: `http_proxy`, `https_proxy`,
    `all_proxy`, `HTTP_PROXY` and `HTTPS_PROXY` all set to `http://127.0.0.1:9`.
  - In a worktree, run `xmake f -P $W -o $W/build -m release -y`, then `xmake b -r -P $W <target>`. For the main checkout,
    run `env -C /home/mada/ygo-agent xmake ...`.
  - Compare the binary hash with what you expect. `tests/edison/run.py` refuses a module older than its sources.
- **A new worktree needs the ignored files:**
  - copy `assets/locale/en/cards.cdb`;
  - link `scripts/script` to `/home/mada/ygopro-scripts`;
  - generate `build/edison-pool-audit-2026-11-04` with `tools/edison/pool_audit/build_codelist.py` before any soak.

  `tools/edison/hardening/soak.py` allows at most 6 workers.
- **Old worktrees.** Many old worktrees under `.claude/worktrees/` keep review fixtures and evidence builds, for example
  `sarc-fix/build/sarc/` with the hand-built sanitizer and mutant tooling. Leave them unless the owner agrees to a cleanup.

## Memory and notes

Project memory notes load automatically in your sessions. Some of them were written for earlier sessions, and where they
conflict with this handoff, this handoff wins. In particular, the note about Sol reviewing all new code is superseded by
the Sol section above. Remove a note's cautions when their reason no longer holds.

## Reports

The owner reads reports and may read them on another device without the files open:
- Lead with the result and what it does not show.
- Give exact numbers with their sample sizes.
- Name the commit and the binary hashes.
- Say which reviewer actually ran.
- Keep each study's evidence under `tests/edison/reports/<study>-<date>/`, and use a fresh output directory for every run.

## Where to read

| File | What it holds |
| --- | --- |
| [edison-roadmap.md](edison-roadmap.md) | Goal, milestones, decisions, standing rules |
| [opus-5.5-handoff-2026-11-04.md](opus-5.5-handoff-2026-11-04.md) | Simulator invariants and observation contracts |
| [edison-m3-protocol.md](edison-m3-protocol.md), [edison-heldout.md](edison-heldout.md) | Stage A protocol, and the results of both stages |
| [edison-m3b-protocol.md](edison-m3b-protocol.md), [edison-m3b-search.md](edison-m3b-search.md) | Stage B protocol and its search check's design, as frozen |
| [edison-learner.md](edison-learner.md) | The M1 network, trainer, league and GPU setup |
| [edison-search.md](edison-search.md), [edison-m2-protocol.md](edison-m2-protocol.md) | Search, PIMC and the M2 test |
| [edison-forward-model.md](edison-forward-model.md), [edison-native-net.md](edison-native-net.md) | State copies for search and the native forward pass |
| [edison-deck-labels.md](edison-deck-labels.md) | The interface defect that passed 567 tests, and the prompt differential |
| [edison-corpus.md](edison-corpus.md) | The 1,324-list corpus, legality and the privacy check |
| [edison-hardening.md](edison-hardening.md), [edison-certification.md](edison-certification.md) | Engine patches by revision, and every certification case |
| [edison-rules-conformance.md](edison-rules-conformance.md), [edison-trigger-order.md](edison-trigger-order.md) | Rules defects and the owner's rulings |
