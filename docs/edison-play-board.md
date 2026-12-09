# Edison play board

**Status: a person can play the networks on a board in the browser, and each game is recorded as a position-loader
script (December 8, 2026). Built for the owner's games against the networks. The owner has played four games, won
all four, and marked plain mistakes by the networks in each, which the records confirm, with the networks falling
behind by about a card a turn; where it was asked, the search did not avoid the mistakes reliably (below).**

Why: the networks go on where tournament players stop, and neither more search nor games between the networks see
that as a mistake ([loader report](edison-position-loader.md)). A strong player at the table tests it directly, and
a game played in our own engine is recorded exactly: every decision of both seats, with no log to decode.

## How to play

```bash
tools/edison/play/build.sh
```

```bash
JAX_PLATFORMS=cpu .venv/bin/python tools/edison/play/board.py
```

Then open `http://localhost:8765` in a browser on the same computer and press New game. Pick your list, the
networks' list, who goes first, and whether the networks play alone or with a search.

- The legal moves are listed on the right and the cards they belong to are outlined on the board. Click a card or a
  listed move. Keys 1 to 9 take that move; Space passes a "Respond?" prompt or answers No.
- Phases: on your turn the phases you can go to are lit in the bar between the two fields, and the same moves are
  in the list, in gold. The engine offers one step at a time: the Battle Phase from Main Phase 1, then Main Phase 2
  or the end of the turn. Clicking End, or the E key, ends the turn from anywhere by taking those steps. There is no
  Battle Phase on the first turn, and with nothing able to attack the engine goes on to Main Phase 2 by itself.
- The engine asks at every point the rules allow a response, as an automatic simulator does. Dueling Book does not.
- Point at any card you can see to read it. Graveyards and banished cards open as lists.
- At the end of your turn with more than six cards you choose which to discard ("End Phase: discard for hand
  size"). See "The hand-size discard" below: the networks do not choose theirs.
- "Choose zones for me" (on by default) puts a card in the first free zone. A decision with one legal option is
  made for you.
- The note box keeps a line with the game at the point it was written: use it to mark a mistake by the networks.
- Card text comes from the pinned card database, which has current wording; the rules are the March 2010 engine's.

## What the person is shown

The binary's `view SEAT` is the only source, and it names a card only where that seat may know it
(`edison_play.cpp`, `seen_by`):

- the seat's own cards in its hand, on its field, banished and in its Extra Deck;
- any card in a Graveyard, a face-up banished card, a face-up card on the field;
- an opponent's card in the hand or face-down on the field that the true duel's public memory tracks for that seat
  (`fm_deal.h`): shown by a reveal, or seen going there, and not since mixed with unseen cards. The search's deal
  pins the same cards for the same seat, so the person and the search are held to one rule;
- a card of the seat's own Deck only as an option a search offers.

Everything else is a place and a position. The event log is the difference between two such views, so it cannot
name a card they do not. Card ids are removed before anything is sent to the page. The networks' probabilities,
their option rows and both Deck orders stay in the server and the record.

**That the networks are asked something is hidden too.** The engine puts a "Respond?" prompt only to a seat that
holds something to respond with, so knowing the networks were asked is knowing they hold a Trap or a hand effect.
The binary gives the kind of prompt and the options only to the seat that is asked. The server never gives the
page the live game: it publishes a snapshot when the person is asked, when the game ends, and after a move of the
networks that changed something the person can see, and the page reads only the last snapshot. A prompt the
networks decline leaves nothing in what is published, in the count of decisions the page is given (the person's
own only) or in when it is published. This was the independent review's main finding against the first version,
which sent the live view with the pending prompt's kind in it.

With a search this does not hold for time. The search takes a moment on each choice the networks have, so a pause
before nothing happens can be noticed. Play against the networks alone where that matters.

The page is given the person's Deck cards a search offers by name only, not by their place in the Deck. An error's
detail stays in the server's log; the page is told only that the game stopped.

Because events are differences between decisions, an action that starts and resolves with no decision in between
shows as its result (a Spell "goes from the hand to the Graveyard" and its effect is seen on the board), not as an
activation line. A log taken from the engine's own messages would say more and is not built.

## The networks' seat

`rank` evaluates the acting seat's own observation through each of round 7's three networks, as the loader's rank
does. The move is the option with the highest mean probability among those the repeat guard allows, the same
definition as "the networks' move" in the agreement measure. With a search, the first network's search chooses
(budget 64 or 512, depth 48, four candidates), and the search is told the person's list, as in all of this
project's search games. The networks alone are told nothing.

**Passing again.** The engine may ask a seat "respond?" twice with nothing changed in what the seat sees: two
windows of one phase. The repeat guard, made to stop loops, then takes away the pass it has already seen, and what
is left is to activate something. In 40 games between the networks that was 92 of 4,687 decisions (2.0%), in 33 of
the games: a card or a cost spent by the guard, not by the networks' choice. Found in the owner's first game.
Passing a response window cannot loop, so on the board the networks pass again there, as they did at the same
sight a moment before; the decision is recorded with `passed_again`. With the change, the same 40 pairings ran to
5,496 decisions with 283 such passes. This is the board's rule only. The guard in self-play, training and every
measured game is unchanged, and what it has cost there is not measured.

**The hand-size discard.** In the environment this project inherited, the End Phase discard for hand size is not a
decision: the environment picks the card at random, for both seats, in every game the networks have played or
been trained on. The owner met it in their third game, wanting to discard Treeborn Frog to have it ready for the
next turn, and not being asked. The engine wrapper now has a setting, off by default, that puts the discard to a
seat as an ordinary choice; the loader's script op `discard_choice SEAT...` turns it on, and the board writes it
for the person's seat. The networks' seat keeps the random discard: they have never seen the choice. That the
networks cannot choose a discard at all is a gap in them, not in the board, and stands for a later round.

## The record

Under `/home/mada/ygo-agent/build/edison-play/games/<start time>/`, outside the repository:

- `game.script`: the two lists, both Deck orders, the start seed and every `play INDEX HEXROW`.
  `position.py show game.script` replays it, so every loader tool reads these games.
- `decisions.jsonl`: one line a decision. For the networks: each network's probabilities and the choice. For the
  person: the words shown, the choice, the seconds taken, and whether the table made it (a forced or zone choice).
- `notes.jsonl`, `meta.json` (lists, seats, seeds, the networks' and the binary's hashes, the result).

Seeds: start seeds 98200000 to 98299999; search seeds 106000000 to 106999999; Deck orders from a recorded seed.

## How it is built

`edison_play.cpp` includes `edison_position.cpp` whole with its `main` renamed, and adds a loop of its own with
three ops (`view`, `rank`, `search`) beside the loader's `decks`, `order`, `seed`, `discard_choice` and `play`.
Given a command word (`show`, `serve`, ...) it runs the loader's own `main`, so `EDISON_POSITION_BIN` may name it.
Until the loader's binary is rebuilt from the present source, that is how a board game with a `discard_choice`
line is replayed: the older binary refuses the line, it does not misread it. It adds no rule and no
engine state: the duel is started and stepped by the code the loader's acceptance test covers. The loader's source gained the one op; its binary is not rebuilt yet. `play.py` is the game (deal, the networks' moves, views into words and events, the
record), `board.py` the server (127.0.0.1 only) and `board.html` the page. One process holds one duel.

## Tests

`tools/edison/play/test_play.py`: the driver, on games between the networks over random pairs of the 21 lists. At
every decision it reads both seats' views and holds them against each other: each seat's own cards are all named in
its own view, so the other seat's view of them must agree on every place and position, name no face-down card
without the memory flag, give the hand as a count, and tell of no hand card that is not there. Only the acting
seat's view carries the prompt and the options. Option words and event lines may name only cards the views name.
After each game the script is replayed by `position.py show` in a fresh process and must end with the same winner.

`tools/edison/play/test_board.py`: the server, played through HTTP on its own port and record folder by a client
that clicks at random; every fourth game with the small search. Every state the page would be given is checked: no
card id, option row, spec or global decision count; no options and no word of who is asked unless the person is; no
Deck place on a Deck option; the card texts sent are exactly the cards named. A stale click, a post from another
site's page and a request under another host name must be refused. Each record must replay to its winner.

December 8, on the code as committed: the driver's test over 40 games (5,526 decisions, 8,070 event lines) and the
server's over 8 games (9,696 states read, 204 clicks), no failure. An earlier 60-game run of the driver's test
(8,177 decisions) also passed, before the prompt was withheld from the other seat.

**Independent review (December 8).** A reviewer with the hidden-information rule as its main question read the
code and ran its own hunt: 298 games, about 38,000 decisions, both seats' views compared at each. It found no named
card that the viewer could not know; it traced the cards named from memory by hand (all were shown by a card's
effect or seen moving); and it confirmed that the networks' evaluation matches the loader's `rank` and that
records replay to the same views. Its findings, all fixed: the pending prompt's kind reached the page (above); the
person's Deck places in option specs; error text that could carry the networks' option row; opponent hand cards
known to the person showing as bare numbers; the networks' files re-exported in place at each new game, which a
second process could read half-written (now exported into the board's own folder under a lock); a card menu left
open could send an old option under a new decision number; no check of the Host header, and a bad Content-Length
could hang a request. Not checked by the reviewer: the page in a browser, and the time a 512-playout search takes.

Known and left: the public memory forgets by counts between decisions, so an effect that both Sets from the hand
and removes a face-down card in one step could slip past it; none was found. Whether a player may look at their own
face-down banished cards is taken as yes.

## The owner's games (December 8 and 9)

**First game.**

Frog Monarch against the networks alone on `blackwing`, the owner first. The owner won on turn 5 and wrote three
notes. The record was replayed with each network's probabilities, and the search was asked at the same points
(first network, 64 and 512 playouts, the board's seeds for that game).

- **Mind Control in Main Phase 2** on the owner's only monster, with nothing to Tribute it for and no Tuner: the
  monster went back at the End Phase. Owner: a card wasted for no benefit. The networks gave it 0.55 (0.70, 0.65,
  0.32), ending the turn 0.21. The search at 64 playouts also plays it; at 512 it ends the turn. Its four options
  lie within 0.05 of each other at either budget, so neither choice is a finding.
- **Royal Oppression against Treeborn Frog, five times in one Standby Phase**, 800 Life Points each, 4,400 down to
  400. Owner: a mistake, as Treeborn Frog can be activated again and again. Each time the networks gave it 0.57 to
  0.60 and disagreed among themselves (0.45 to 0.73). The search passes at the first two by 0.03 to 0.04 and then
  sees no difference: it already puts the networks' result at -0.96 to -1.00 either way. The sixth activation could
  not be answered, and Caius the Shadow Monarch's effect ended the game.
- Between the two, the repeat guard made the networks flip Royal Oppression in the Draw Phase, where they had just
  preferred to pass (0.51 to 0.49). That is the rule changed under "Passing again".

**Second game.** The same lists, the networks first; the owner won on turn 8, with two notes. Played before the
server took up "Passing again", so the guard again flipped Royal Oppression in a Draw Phase (pass 0.82).

- **Bottomless Trap Hole, then Torrential Tribute chained on top of it**, against one Tribute Summoned monster.
  Owner: Bottomless alone would have banished it; with both, Torrential Tribute resolves first, the monster is only
  destroyed and Bottomless has nothing left, so one Trap is wasted and the other made worse. The networks gave
  Bottomless 0.56, then Torrential Tribute on top 0.61 (0.74, 0.56, 0.53).
- **Royal Oppression against Treeborn Frog again**, three times (0.57, 0.56, 0.52), 2,400 Life Points; the fourth
  time they passed at an even 0.50.

**Third game.** The owner first, 15 turns, the owner won; three notes. Played with "Passing again" (14 such passes).

- **Book of Moon on their own Dark Grepher**, in their own Battle Phase after their attacks. Owner: no reason for
  it, a card lost. The networks gave activating it 0.76 (0.55, 0.95, 0.79).
- **Brain Control, 800 Life Points, on a Monarch** that then could neither attack (the owner had Dupe Frogs out)
  nor be Tributed. Owner: a card and 800 Life Points for nothing. 0.46 (0.15, 0.57, 0.66).
- **Book of Moon not chained to Caius the Shadow Monarch's effect.** Owner: face-down, Caius could not have
  attacked that turn, and the Book was lost either way. The networks passed at 0.75.

**Fourth game (December 9).** The owner first, 25 turns, the owner won without losing a Life Point; four notes.
Played with "Passing again" (14 such passes). On turn 3 the owner used Substitoad's effect four times and ended with
two Dupe Frogs on the field; from turn 4 to the end the networks were not offered one attack.

- **Royal Oppression not used against Substitoad.** Owner: a mistake not to stop it. The card was set, and the
  owner knew it from Trap Dustshoot. (Corrected December 9: this line said a face-down copy cannot answer the
  activation it is chained to. Tried in the engine, it can: flipped in answer to an effect that Special Summons,
  the engine asks at once whether to use it, and yes pays 800 and stops the Summon. So each of the four
  activations could have been stopped from face-down.) The networks left it face-down through all of turn 3: at 13 prompts up to the last Substitoad
  activation they gave turning it up 0.18 to 0.33. They turned it up on their own turn 4, in a Battle Phase with no
  attack to make, at 0.52, with the lock already built. Would they have used it face-up? The record was replayed
  with the card turned up in turn 3's Draw Phase and the owner's moves kept as played: the networks pass at all
  four Substitoad activations, giving the answer 0.37, 0.35, 0.36 and 0.39. So both steps are missing. In the first
  two games the same card was paid for eight times against Treeborn Frog at 0.52 to 0.60; in this one they passed
  Treeborn Frog each time (0.58 to 0.65). The replay holds the owner's moves fixed, which a player who saw the card
  face-up might not have kept.
- **Mystical Space Typhoon on their own Black Whirlwind** (turn 4). The owner had no Spell or Trap on the field, so
  its only targets were the networks' own three: Black Whirlwind, activated two decisions before, Royal Oppression
  and Bottomless Trap Hole. Owner: a huge mistake. Activating it 0.28 (0.24, 0.19, 0.40), against the Battle Phase
  0.25, Royal Oppression 0.22 and setting it 0.17; then Black Whirlwind 0.40 (0.48, 0.19, 0.54), Royal Oppression
  0.37, Bottomless Trap Hole 0.23. Two cards for none.
- **Book of Moon on Substitoad in their own Battle Phase** (turn 6), with no attack on offer before it or after.
  Owner: Book of Moon is the card that breaks the lock, turning one Dupe Frog face-down when the other monsters can
  then be attacked, and should have been kept for that. 0.54 (0.42, 0.44, 0.74) against going on; the target
  Substitoad 0.32, Treeborn Frog 0.28, the Dupe Frogs 0.19 and 0.12.
- **Brain Control again** (turn 22): 800 Life Points for a Monarch that could not attack past the Dupe Frogs and
  was not Tributed, back at the End Phase. Owner: for no reason, and a card lost. 0.61 (0.42, 0.76, 0.65). The
  same play as in the third game.

The game was played without the search. Asked afterwards at these positions, a search of 512 playouts turns Royal
Oppression up at the first two Substitoad activations and does not activate the Typhoon; it cannot tell the Book
of Moon from going on, and at the Brain Control it counts the game lost whatever is played. The table and the
value head's reading of all four games are in the [design that followed](edison-league-design.md).

**Cards.** The owner's reading of the games: the networks lose card advantage, which is why the owner wins
with a full hand. The records say the same. The owner's cards in hand and on the field less the networks', at the
first decision of each turn:

| Game | By turn |
|---|---|
| 1 | +1, 0, +2, +3, +4 |
| 2 | -1, 0, -1, +1, +2, +3, +3, +4 |
| 3 | +1, 0, +2, +1, +4, +5, +6, +7, +8, +8, +9, +9, +11, +9, +10 |
| 4 | +1, -1, +1, +1, +4, +4, +6, +5, +6, +5, +6, +5, +6, +3, +5, +3, +4, +4, +5, +5, +5, +5, +7, +7, +8 |

In the third game the networks held one card or none in hand from turn 5 to the end and the owner six to eight,
while the networks led 8,000 to 2,300 on Life Points and could not finish in ten turns. In the fourth the networks
held one card or none in hand from turn 5 to turn 21 and the owner three to seven; the gap opened on turn 4,
the turn of the Mystical Space Typhoon, and stayed.

Is that the networks against anyone, or against a player who makes them pay? Cards a player keeps after each of
their own turns (hand; share of turns ending with one card or none; hand and field together), for tournament
players in the 88 cleanly followed games and for the networks in 88 games against each other on random pairs of
the 21 lists:

| Own turn | Players: hand | 0 or 1 | hand + field | Networks: hand | 0 or 1 | hand + field |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 3.74 | 6% | 5.69 | 3.44 | 12% | 5.58 |
| 2 | 2.94 | 13% | 5.22 | 2.80 | 22% | 4.69 |
| 3 | 2.50 | 27% | 4.57 | 2.34 | 37% | 4.27 |
| 4 | 2.14 | 41% | 4.35 | 2.09 | 42% | 3.93 |
| 5 | 1.91 | 47% | 4.07 | 1.94 | 46% | 3.78 |

The same direction, and small: the networks end their first three turns with an empty or one-card hand about half
again to twice as often as players do, and hold 0.1 to 0.5 fewer cards in all. The lists differ between the two
columns (tournament lists against the registry's), no interval is given, and this was not designed before it was
run, so it is a description and not a test. Its use is the contrast: against each other the networks lose cards at
nearly a player's rate, because the other side wastes as much; against the owner the gap opens by a card a turn.
Games between these networks cannot see what the owner sees.

What it shows, from four games: these are not the stopping habit. They are costs paid for nothing, at choices the
networks hold near even and split on, and the search does not settle them because its playouts are the same
networks' play on both sides. The fourth game adds the other side of the same fault: a card kept back where it
decided the game. The networks do not tell the Special Summon that can be made again next turn (Treeborn Frog)
from the one that builds a lock (Substitoad), and they never found the way out of the lock they then sat under
for the rest of the game. Both points are exact loader positions with the owner's verdict, kept with the game
outside the repository.

## Limits

- The first three games were played before the discard choice: in them the owner's hand-size discards were random.
- Three finished games by a person so far, one matchup (Frog Monarch against `blackwing`), the networks alone.
- With a search, the time the networks take can tell that they were asked something (above).
- The 21 old lists only, with round 7's networks. The wider networks and added lists are not wired in.
- One game at a time, one browser. No takebacks: a misclick stands, as the record must be the game.
- Conceding is recorded by the server; the engine has no such move, so a conceded game's script stops mid-duel.
- If the engine fails on a move the game is void and ends there; the record keeps what was played.
- A prompt does not always say what it is for. The panel shows the chain and your last choice, which usually
  settles it.
