# Edison: learning from results against an opponent that punishes (design)

**Status: stage 1 is played (December 9, 2026) and reads "Neither" by the rule written before it. The exploiters
ended 3.5 points weaker than the networks they were copied from, against their targets and against the other
networks alike, so stage 2 is not earned. It does not show the networks are hard to exploit: it shows that this
training loses ground from them ([result](#stage-1-result-december-9)). The design was written the same day at
the owner's request, and the owner said to start stage 1.**

The owner asked whether to build the networks the way AlphaGo Zero was built. This is the answer as a plan: what we
already do of that method, what we take from it now, and the one thing it did not need and we do.

All strength here is against these networks, which are weak pilots. Nothing here is a statement about human play.

## The problem, from the record

- **The loop has nearly stopped.** The [pilot](edison-distill3.md) trains each network to copy what a search
  prefers. Its step shrank from 1.9 points to 0.7 a round, and an eighth round by the same recipe scores 50.4%
  against the seventh ([report](edison-distill4.md)). Keeping every round's rows gives 51.5%.
- **A strong player beats them easily, by cards.** The owner has played four games on the
  [board](edison-play-board.md) and won all four, marking eleven mistakes, all confirmed in the records. The
  networks fall behind by about a card a turn. Each mistake is a card or a cost spent for nothing, or a card kept
  back where it decided the game, at a choice the networks hold near even.
- **Games between the networks cannot see it.** Against each other they keep cards at nearly a tournament player's
  rate, because the other side wastes as much. A wasted card costs nothing when nobody collects on it, so no
  amount of the present self-play teaches that it is a mistake.

## What was read first (December 9)

Two readings on the owner's four games, to see which part is at fault. Descriptions of four games in one matchup,
not tests.

**The value head.** Each network has a second output, its own estimate of the result from the seat it plays (+1 a
win, -1 a loss). It was trained on results when the sealed networks were made (245,760 games each) and no round
since has trained it, while the choices moved ten points. Read at every decision of the networks in the four games:

- It is not blind. In the fourth game it sat between -0.2 and -0.55 through the lock and reached -0.97 at the end.
- It follows what is on the table more than what is in hand. In the third game it read +0.34 and +0.25 on turns 8
  and 10, when the networks led 7,600 to 2,300 on Life Points and the owner led by seven and eight cards.
- It registers two of the wasted cards afterwards: from -0.20 to -0.38 across the Mystical Space Typhoon on their
  own Black Whirlwind, and from -0.52 to -0.67 across the Book of Moon. The choices that played them gave them
  0.28 and 0.54. So the estimate and the choice disagree, and the choice wins.
- It likes what does not last. Holding the owner's Monarch under Brain Control it went up from -0.79 to -0.57, and was
  at -0.84 a turn later when the Monarch had gone back.
- The three networks differ widely on the same position, by up to 0.6.

**The search**, at the fourth game's marked positions (first network, 64 and 512 playouts, the board's seeds):

| Position | The networks played | Search, 64 playouts | Search, 512 playouts |
|---|---|---|---|
| Substitoad, first activation | pass | pass (turning Royal Oppression up is ahead by 0.06, under its margin) | **turns it up**, ahead by 0.12 |
| Substitoad, second activation | pass | pass (ahead by 0.10, under its margin) | **turns it up**, ahead by 0.19 |
| Mystical Space Typhoon with only their own targets | activate | sets it, ahead by 0.10 | goes to the Battle Phase, ahead by 0.03 |
| Book of Moon in their Battle Phase | activate | goes on, by 0.01 | goes on; the two are level |
| Brain Control, turn 22 | activate | every option -1.00 | every option -0.99 |

The larger search finds the first mistake and avoids the second by a little. It cannot tell the third, and by the
fourth it counts the game as lost whatever is played. The search uses the first network, and "ahead" is against
the move played. Alone, that network would itself have gone to the Battle Phase in place of the Typhoon (0.27
against 0.24) and gone on past the Book of Moon (0.58); the three together chose otherwise. At the last three
positions the playouts put the networks 0.2 to 0.5 lower than the value head does, which suggests the head, fitted
to an earlier network's games, is too hopeful about this one's.

**What follows.** Three parts are weak and they are different parts: the choices spend cards the estimate would
not; the estimate is stale and reads the table, not the hand; and the search, which is the teacher in the loop,
plays out every line with the same choices on both sides, so it values a wasted card at what these networks would
collect for it, which is little.

## What AlphaGo Zero did, and what we do of it

| AlphaGo Zero | Here |
|---|---|
| The network plays itself, a search choosing each move | Yes, in the label games of each round (1,680 a round) |
| The choices are trained toward what the search preferred | Yes: this is the pilot's loop |
| The estimate is trained on who won those games | **No.** Held fixed for seven rounds |
| The search looks ahead with the network's estimate, building a tree | Partly: playouts by the network's choices to a depth, then the estimate; no tree |
| Every card of the position is in view | **No.** Hands, set cards and Deck orders are hidden; the search deals them at random from what is known |
| About 4.9 million games, a network of millions of weights | 1,680 search games a round; 326,424 weights |
| The opponent is always the latest self | The same, and **this is the part that fails here** |

In Go the search finds the punishment for a bad move, so playing oneself is enough. Here the search plays the
opponent as the network would, and the network does not punish. The program made for StarCraft, a game with
hidden information, did not rely on the latest self alone: it added opponents trained only to beat the current
one. That is the addition.

## The plan, in three stages

Each stage has its reading written here before it is run, and the next stage is not earned unless the reading
says so. Training rewards are results only: a win, a loss or a draw. Nothing is rewarded for holding cards, which
would teach hoarding in place of playing well.

### Stage 1. Can a network of the same kind beat them by learning to? (about a day of machine time)

*The settings and the reading in this section were fixed on December 9, after the owner said to start and before
any training game.*

For each of round 7's three networks, an **exploiter**: a copy of it, trained on results, whose only opponent is
that network, frozen. The exploiter sees what any seat sees and no more.

- **Training.** The learner's own loss, update and settings, unchanged (`tools/edison/learner/train.py`: learning
  rate 3e-4, four epochs, clip 0.2), with every weight free and a new optimizer. 640 rounds of 12 cells of 8 games,
  61,440 games a network, a quarter of what made the sealed networks. Each cell is a random ordered pair of the 21
  lists and a random seat, drawn as the learner draws them, by the seed base and the round alone.
- **Where this differs from how the sealed networks were trained,** noted before the first game: they trained at
  learning rate 1e-3 and with identity dropout (most games hid some known cards behind the unknown row); the
  exploiters train at 3e-4, the rate of every training since, and with no dropout, since they are read on the 21
  lists with every card known. Each run's optimizer seed is its network's number.
- **The opponent** plays in training as it plays in every reading: its top choice, with the repeat guard. The
  exploiter samples its moves while it trains and is read playing its top choice with the guard.
- **Snapshots** at rounds 80, 160, 320 and 640. The reading is round 640's. The earlier ones play their target only
  and are a curve to look at.

**The games read.** Every ordered pair of the 21 lists, both seats, on four new blocks of seeds: 3,360 games for
one network against another. Each exploiter plays its target and each of the other two round-7 networks, and the
round-7 networks play each other on the same seeds. Without search. Ranges are 95%, from resampling the list
pairs, as in the pilot.

- **A:** the exploiters' score against their own targets, the three pooled. A network against itself scores 50% on
  this layout by construction, so A less 50 is what the training gained against the target.
- **B:** against the other two round-7 networks, the exploiter's score less its start's score against the same
  opponent, game by game. This is what the training gained against networks it never met.
- **D:** A less 50, less B.

The reading:

- **Exploitable:** A is 55% or more with its range above 53%, and D is 2 points or more with its range above 0.
  The networks have holes a few hours of training finds. Stage 2 is earned.
- **Plain improvement:** not the above, and A is 53% or more with its range above 50%. Learning from results
  still adds to these networks where the copying step has stopped. Stage 2 is earned, with past selves in place of
  exploiters as the first thing to try.
- **Neither:** otherwise. At this cost their own kind does not beat them, and the owner's games stay the only
  punisher we have. Stage 2 is not earned; the next design learns from the owner's games and the tournament
  players' directly.

A, B and D are also given network by network, as description. One training a network, so the ranges do not carry
the luck of training.

Also read, as description: in the exploiter's games against its target, the waste meters below, set beside the
same meters in the target's games against itself. Does the exploiter win the way the owner does, by cards, or by
something a person would not count (a quirk of the simulator, the repeat guard's forced moves)? And on Frog
Monarch: how often does it reach two Dupe Frogs, and how many turns does its target then pass without an attack?
The meters are first run on the owner's four games, where what they should find is known.

### Stage 1: result (December 9)

**Neither**, by the rule above. Three trainings of 640 rounds, run together, a little under two hours each: 61,440
games for networks 1702 and 1703, and 61,408 for 1704, where four cells of eight games reached the decision limit
and were dropped as the trainer does. The reading: 50,400 games for the verdict and 30,240 for the curve, none
void. Scores are in `tests/edison/reports/league-2026-12-09/`.

| | Pooled | 1702 | 1703 | 1704 |
| --- | --- | --- | --- | --- |
| A: against its own target | 46.48% (45.57 to 47.38) | 47.50 (46.01 to 49.02) | 46.90 (45.45 to 48.33) | 45.03 (43.48 to 46.61) |
| B: against the other two, less its start | -3.30 points (-3.95 to -2.64) | -2.90 (-4.29 to -1.50) | -2.17 (-3.60 to -0.72) | -4.84 (-6.29 to -3.36) |
| D: A less 50, less B | -0.22 (-1.23 to 0.77) | 0.40 (-1.50 to 2.35) | -0.93 (-2.80 to 0.95) | -0.13 (-2.10 to 1.88) |

The curve, each snapshot against its own target (3,360 games a point):

| Round | 1702 | 1703 | 1704 |
| ---: | ---: | ---: | ---: |
| 80 | 47.5 | 47.4 | 45.4 |
| 160 | 46.2 | 46.3 | 45.6 |
| 320 | 46.7 | 46.9 | 45.0 |
| 640 | 47.5 | 46.9 | 45.0 |

- **The exploiters are weaker than what they were copied from,** by 3.5 points against their targets and by 3.3
  against the networks they never met. D is nothing. There is no sign of anything learned about the target: it is
  a general loss, the same in all three.
- **The loss is there by round 80 and does not move.** 560 more rounds neither win it back nor deepen it.
- **A likely reason, from the trainings' own logs and not tested.** These networks were shaped over seven rounds to
  play their top choice. The learner trains on moves drawn from the network's probabilities, and drawn that way a
  round-7 network scores 37 to 39% against its own top-choice play in the first twenty rounds. The training
  brought that to the mid-forties by round 80, the spread of its choices halving (entropy 0.87 to 0.43), and it
  stayed there to the end. So the games went into making the drawn play less bad, which moved top choices the
  copying had set, and nothing was left over for the opponent.
- **What this answers is narrower than what was asked.** It does not show that the networks are hard to exploit.
  It shows that the learner's training on results, as it stands, loses ground from these networks at this budget.
  Stage 2 as designed uses the same training, so its first reading (nothing lost against round 7) would fail
  before any league could help. Stage 2 is not earned by the rule, and this is the reason behind the rule's word.

**The waste meters** (description; network 1702, the play binary, every ordered pair of the 21 lists on seeds
108500000 onward; 420 games of the network against itself, 840 against its exploiter). Per 100 games of a player:

| | Round 7 against itself | Round 7 against its exploiter | The exploiter |
| --- | ---: | ---: | ---: |
| Own card destroyed by own Spell or Trap | 12.7 | 14.8 | 23.0 |
| Monster taken for a turn and given back unused | 6.5 | 7.6 | 8.5 |
| Payments to stop an effect then activated again | 0.6 | 0.7 | 2.3 |
| Card activated in own Battle Phase, no attack after | 1.1 | 1.0 | 0.2 |
| Turns in the Battle Phase with no attack on offer | 8.5 | 13.6 | 8.8 |
| Cards in hand after own turn (mean) | 2.09 | 2.18 | 1.71 |
| In hand and on the field after own turn (mean) | 4.37 | 4.38 | 4.24 |

The kinds of waste the owner marked are ordinary in the networks' games against themselves: a monster taken and
given back unused about once in fifteen games a player. The exploiter did not learn to keep cards. It ends its
turns with fewer in hand and loses more of its own cards to its own Spells and Traps. The first row counts every
own card lost under Heavy Storm or Torrential Tribute, which is sometimes a fair trade, so it is an upper count.
No ranges: one network, and a description.

**What follows.** By the rule: the owner's games stay the only punisher, and the next design learns from the
owner's games and the tournament players' directly. A fair test of exploitability would need a learner that
trains the way the network is played (holding the choices near the start while the estimate is refitted, or
training the top choice directly). That is a design of its own and is not started.

### Stage 2. A league round (about two days)

The three networks train on results, choices and estimate together, for 245,760 games each, against a league: a
third of the games against exploiters, a third against earlier selves (the sealed networks and rounds 1 to 7), a
third against the present self. Exploiters are retrained against the changed network at intervals. A limit on how
far a step may move the choices, as in the pilot's trainer, guards what seven rounds of copying gained.

Then a fresh exploiter is trained against each new network at stage 1's budget. Read:

1. **Nothing lost:** the new network against round 7, head to head, 50% or more with the range above 49%.
2. **Harder to exploit:** the fresh exploiter scores lower against the new network than stage 1's did against
   round 7, the ranges apart.
3. **The exam** (below), described position by position.
4. **The owner plays** three games or more on the board, and the card gap by turn is set beside the first four.

The verdict comes from 1 and 2, which have the numbers to carry one. What matters is 3 and 4, and they are too
few to be more than description; a round that passes 1 and 2 and changes nothing in 3 and 4 has not done what
this is for, and the document will say so.

### Stage 3. The search as teacher again

Not designed here. With an estimate trained on the present network's results, the search's cut-off is measured
again, and the copying loop resumes with every round's rows kept. Whether to give the search a tree, and what a
tree means when the opponent's hand is unknown, is a design of its own.

## The exam: held out, never trained on

- **The owner's marked positions.** Eleven mistakes in four games, exact positions. For each, the probability the
  networks give the marked move (for Royal Oppression against Substitoad, the probability of turning it up). No
  training or tuning reads them. Eleven positions from one matchup and one player: a description.
- **Waste meters**, counted by program in any game, written down from the owner's notes. They were made exact on
  December 9, on the owner's four games (where what they should find is known) and after an independent review,
  before any game of stage 1 was read, and are not changed after one is:
  - cards in hand, and in hand and on the field, after each own turn, and the gap to the opponent by turn;
  - a Spell or Trap that destroys the player's own card: a card it targeted or chose, or any of the player's
    cards under one that destroys both sides' (Heavy Storm, Torrential Tribute). A cost is not counted;
  - a monster taken for a turn that neither attacks, is Tributed nor is used as material before it goes back;
  - Life Points paid to stop an effect the opponent then activates again in the same Phase;
  - a card the player chose to activate in their own Battle Phase with no attack declared after it. Effects that
    trigger after the last attack are totalled apart;
  - own turns in which the player went to the Battle Phase holding an Attack Position monster and was offered no
    attack. Turns with such a monster where the player did not go to the Battle Phase are totalled apart.

  On the owner's four games the meters find every marked mistake they are meant to, and one the owner did not mark
  (game 3, turn 2: Mind Control on a face-down Dupe Frog, given back unused). One known false count: turning a
  Continuous Trap face-up at the battle command counts as a card activated with no attack after it (game 4, Royal
  Oppression).
- **Tournament players' moves** in the cleanly followed games of the [loader](edison-position-loader.md): the
  share of decisions where the networks' move is the player's must not fall.
- **The owner's new games.**

The meters are for reading games, not for rewarding them. They come from four games against one deck and will miss
kinds of waste the owner has not yet been shown.

## What this leaves out

- **A tree search over hidden hands**, and **a larger network**. Both may be needed. Neither is the fault the
  record shows first, and each is weeks of work.
- **The hand-size discard as a choice** in training. The networks have never made it
  ([board report](edison-play-board.md)); switching it on changes every game and would be confounded with the
  league here. A later round.
- **The repeat guard.** In training games it still takes away a pass the seat has just made (2.0% of decisions
  between the networks). An exploiter may learn to profit from it. Its cost is not measured yet and should be,
  before stage 2.
- **More cards.** The networks know the 225 cards of their 21 lists; the [wider line](edison-wide-pilot.md) is
  separate.

## What may go wrong

- The exploiter is the same kind of network and may share the blindness: it may never build the lock or hold
  cards, and beat its target some other way. Stage 1's description is there to see this.
- Training on results after seven rounds of copying may undo part of the copying. Reading 1 guards it.
- Three networks from one line. A gain may be a habit against one's own kin; the sealed networks and the other
  chains are in every reading for that reason.
- The exam is small and from one matchup. A network could pass it and waste cards in ways it does not hold.

## The owner's part

Marked games are the scarce evidence, and the most useful are ordinary strong play in new matchups: the networks
on other lists than `blackwing`, and the owner on other lists than Frog Monarch. A list built only to exploit the
card weakness would show the same fault more loudly, and its cards outside the 225 would read as unknown to the
networks, which is a different weakness. Finding exploits by the hundred thousand games is the exploiter's job.

## Seeds

New to the repository, set aside before any run: 107000000 to 107999999 for stage 1's training (bases 107000000,
107300000 and 107600000 for networks 1702, 1703 and 1704, a block of 300,000 each; the trainer's tests use
107900000 onward), 108000000 to 108999999 for stage 1's readings (the four blocks are 108000000, 108010000,
108020000 and 108030000; the meters' games use 108500000 onward; tests of the reading tools 108900000 onward),
109000000 to 109999999 held for stage 2. The search readings above used the
board's range (106000000 onward) with the board's formula.

## Cost, as estimates

From the sealed networks' trainings (245,760 games in 3.6 to 6 hours a network, sharing the machine): stage 1 an
hour to an hour and a half a network to train and a few hours to read; stage 2 four to six hours a network, with
as much again for exploiters and readings. The trainer is new code on the existing self-play trainers and needs
its own tests and an independent review before stage 1's games count.
