#!/usr/bin/env python3
"""Test 089: a Flip Effect that activates after its monster was shuffled into the Deck, through production.

Under the Edison Damage Step, Ehren shuffles a Set monster it attacks into the Deck after the monster was
flipped, and the Flip Effect still activates. The card is then in a Deck, so its prompt must show the card
without showing where in the Deck it is.

Each case plays seeded duels from a small legal deck through production init_module and env.step, with a
driver that Sets the Flip monster, Summons Ehren and attacks the Set monster with it.

  A  Ryko: the effect is mandatory, so no prompt lists the Deck card. Its yes-or-no prompt arrives with the
     monster in the Deck, no Deck row is shown, and the duel plays to its end.
  B  Penguin Soldier: the effect is optional, so the engine asks about a card in its owner's Deck and names
     its real position. The action row points at the first Deck row, which shows the card and no position;
     prompts at different real positions give the same rows; the opponent sees no Deck row; the answer is
     recorded in history without a row; the duel plays to its end.
  C  Penguin Soldier under the other player's control (Creature Swap): the prompt goes to the player who
     controlled it, about a card in the opposing Deck. No observation can show that safely, so the
     environment aborts as test 088 describes and the cell would void.
"""
import argparse
import json
import os
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT))
sys.path.insert(0, str(ROOT / "ygoenv"))
sys.path.insert(0, str(ROOT / "tools/edison/pool_audit"))
from production_prompt_tests import DB, MARKERS, code_list, code_of  # noqa: E402
from production_deck_label_tests import row_id, write_deck  # noqa: E402

SEED = 80910000
MAX_OPTIONS = 256
MAX_DUELS = 60
VOID_MARKER = "Deck card in unsupported prompt: select_effectyn"
DECK, MZONE = 1, 3                         # Column 2 of a card row.
FACE_DOWN_DEFENSE = 6                      # Column 5 of a card row.
IDLE, CHAIN, CARD, EFFECTYN, YESNO, BATTLE = 1, 2, 3, 6, 7, 8  # Column 3 of an action row, in _msgs order.
ACT_SUMMON, ACT_MSET, ACT_ATTACK, ACT_ACTIVATE, ACT_CANCEL = 4, 5, 6, 8, 9
PHASE_BATTLE, PHASE_END = 1, 3             # Column 7 of an action row.
EHREN, RYKO, PENGUIN, SWAP = "Ehren, Lightsworn Monk", "Ryko, Lightsworn Hunter", "Penguin Soldier", "Creature Swap"

# label: (title, expectation, cards and copies, the Flip monster)
CASES = {
    "A": ("EHREN SHUFFLES A SET RYKO", "the mandatory Flip Effect's yes-or-no prompt arrives with no Deck row shown, and the duel goes on",
          [(EHREN, 3), (RYKO, 3)], RYKO),
    "B": ("EHREN SHUFFLES A SET PENGUIN SOLDIER", "the optional prompt shows the card on the first Deck row, never its position, and the duel goes on",
          [(EHREN, 3), (PENGUIN, 3)], PENGUIN),
    "C": ("THE FLIP MONSTER WAS UNDER THE OTHER PLAYER'S CONTROL", "the prompt is about a card in the opposing Deck, and the environment aborts on it",
          [(EHREN, 3), (PENGUIN, 3), (SWAP, 3)], PENGUIN),
}


def worker(label, codes, deck):
    import numpy as np
    import ygoenv
    from ygoenv.ygopro import init_module
    from soak_worker import check_contracts
    init_module(str(DB), str(codes), {"deck": str(deck)})
    id_to_code = {i + 1: int(line.split()[0]) for i, line in enumerate(codes.read_text().splitlines())}
    code_to_id = {code: cid for cid, code in id_to_code.items()}
    db = sqlite3.connect(DB)
    ehren, swap = code_to_id[code_of(db, EHREN)], code_to_id[code_of(db, SWAP)]
    flip = code_to_id[code_of(db, CASES[label][3])]
    trace = Path(os.environ["EDISON_PROMPT_AUDIT"]) / f"audit-{os.getpid()}.jsonl"
    position = 0
    seen = set()
    prompts = []       # Case B: (real Deck position, action rows, the card's row)
    decisions = 0

    def new_lines():
        nonlocal position
        if not trace.exists():
            return []
        with trace.open() as stream:
            stream.seek(position)
            text = stream.read()
            position = stream.tell()
        return [json.loads(line) for line in text.splitlines() if line]

    for duel in range(MAX_DUELS):
        seed = SEED + (ord(label) - 65) * 1000 + duel
        env = ygoenv.make("YGOPro-v1", env_type="gymnasium", num_envs=1, num_threads=1, seed=seed, deck1="deck", deck2="deck",
                          play_mode="self", player=-1, async_reset=False, greedy_reward=False, oppo_info=False,
                          max_options=MAX_OPTIONS, max_steps=10000, max_episode_steps=10000, timeout=10, verbose=False)
        rng = random.Random(seed ^ 0xED150)
        obs, info = env.reset()
        attacked = {}          # defending seat -> its Deck size when Ehren attacked its Set monster
        answered = set()       # seats that accepted the optional prompt and have not decided since
        found = False
        while True:
            count = int(info["num_options"][0])
            assert 0 < count <= MAX_OPTIONS and not info["action_overflow"][0], "action overflow"
            problem = check_contracts(obs, 0, count, id_to_code)
            assert problem is None, f"Observation contract: {problem}"
            cards = obs["cards_"][0]
            offered = obs["actions_"][0, :count]
            seat = int(info["to_play"][0])
            decisions += 1
            ids = cards[:, 0].astype(np.int32) * 256 + cards[:, 1]
            own, other = cards[:, 4] == 0, cards[:, 4] == 1
            in_deck, in_mzone = cards[:, 2] == DECK, cards[:, 2] == MZONE
            # Whatever the prompt, a Deck row never carries a position and an opposing Deck row never shows a card.
            assert not cards[in_deck, 3].any(), "A Deck row carries a position"
            assert not ids[in_deck & other].any(), "An opposing Deck card is shown"
            own_deck_rows = [int(i) + 1 for i in np.flatnonzero(in_deck & own)]
            shown_rows = [row for row in own_deck_rows if ids[row - 1]]
            option_ids = [row_id(a[1:3]) for a in offered]
            msg = int(offered[0, 3])
            lines = [record for record in new_lines() if record["type"] == "decision"]
            shown = lines[-1] if lines else None

            if seat in answered:
                # The accepted prompt is in this seat's history, behind at most the choices that resolved the
                # effect: the card, and no row.
                history = obs["h_actions_"][0]
                newest = next((row for row in history if int(row[3]) == EFFECTYN), None)
                assert newest is not None and row_id(newest[1:3]) == flip and int(newest[4]) == ACT_ACTIVATE, "History does not record the accepted Flip Effect"
                assert int(newest[0]) == 0, "History keeps a row for the Deck card"
                answered.discard(seat)
                seen.add("history")
            if label == "A" and msg == YESNO and seat in attacked and len(own_deck_rows) == attacked[seat] + 1:
                # Ryko's effect is on the Chain while Ryko is in the Deck. Nothing of the Deck is shown.
                assert not shown_rows, f"A Deck row is shown at a prompt that lists no card: {shown_rows}"
                assert not offered[:, 0].any(), "A yes-or-no option points at a row"
                seen.add("prompt")
                found = True
            deck_prompt = (shown is not None and shown["msg"] == "select_effectyn" and shown["options"]
                           and shown["options"][0]["spec_kind"] == "deck")
            action = None
            if deck_prompt:
                entry = shown["options"][0]
                assert shown["player"] == seat and entry["controller"] == seat, "The prompt is not about this player's own Deck card"
                assert seat in attacked and len(own_deck_rows) == attacked[seat] + 1, "The Deck prompt does not follow Ehren's attack on a Set monster"
                assert count == 2 and msg == EFFECTYN, f"Not a two-option effect prompt: {count} options"
                yes, no = offered[0], offered[1]
                assert int(yes[4]) == ACT_ACTIVATE and int(no[4]) == ACT_CANCEL and not no[:3].any(), "Options are not activate and cancel"
                assert row_id(yes[1:3]) == flip == entry["expected_id"], "The option does not name the Flip monster"
                row = int(yes[0])
                assert row == entry["row"] == own_deck_rows[0], f"The option points at row {row}, not the first Deck row {own_deck_rows[0]}"
                assert shown_rows == [row] and ids[row - 1] == flip, f"Deck rows shown: {shown_rows}"
                assert int(cards[row - 1, 2]) == DECK and int(cards[row - 1, 3]) == 0, "The card's row is not a Deck row without position"
                prompts.append((entry["prompt_sequence"], offered.tobytes().hex(), cards[row - 1].tobytes().hex()))
                answered.add(seat)
                seen.add("prompt")
                found = True
                action = 0

            # The driver: Set the Flip monster, Summon Ehren, attack a Set monster with Ehren, and otherwise pass.
            opposing_set = bool((in_mzone & other & (ids == 0)).any())
            own_set = bool((in_mzone & own & (cards[:, 5] == FACE_DOWN_DEFENSE)).any())
            own_monsters = int((in_mzone & own).sum())

            def rows(act, cid=None):
                return [i for i in range(count) if int(offered[i, 4]) == act and (cid is None or option_ids[i] == cid)]
            phases = {int(offered[i, 7]): i for i in range(count) if int(offered[i, 7])}
            if action is not None:
                pass
            elif msg == IDLE:
                if label == "C" and opposing_set and own_monsters and rows(ACT_ACTIVATE, swap):
                    action = rows(ACT_ACTIVATE, swap)[0]
                elif rows(ACT_SUMMON, ehren):
                    action = rows(ACT_SUMMON, ehren)[0]
                elif not own_set and rows(ACT_MSET, flip):
                    action = rows(ACT_MSET, flip)[0]
                elif label == "C" and not own_monsters and rows(ACT_SUMMON):
                    action = rows(ACT_SUMMON)[0]
                elif opposing_set and bool((in_mzone & own & (ids == ehren)).any()) and PHASE_BATTLE in phases:
                    action = phases[PHASE_BATTLE]
                elif PHASE_END in phases:
                    action = phases[PHASE_END]
            elif msg == BATTLE:
                if opposing_set and rows(ACT_ATTACK, ehren):
                    action = rows(ACT_ATTACK, ehren)[0]
                    attacked[1 - seat] = int((in_deck & other).sum())
                elif phases:
                    action = phases.get(PHASE_END, next(iter(phases.values())))
            elif msg == CARD:
                # Give or attack the Set monster where there is a choice.
                wanted = [i for i in range(count) if offered[i, 0] and int(cards[int(offered[i, 0]) - 1, 2]) == MZONE
                          and (ids[int(offered[i, 0]) - 1] == 0 or int(cards[int(offered[i, 0]) - 1, 5]) == FACE_DOWN_DEFENSE)]
                if wanted:
                    action = wanted[0]
            elif msg == CHAIN and rows(ACT_CANCEL):
                action = rows(ACT_CANCEL)[0]
            if action is None:
                action = rng.randrange(count)
            if int(offered[action, 4]) == ACT_ACTIVATE and option_ids[action] == swap:
                seen.add("swap")
            if label == "C":
                print(json.dumps({"seen": sorted(seen), "duels": duel + 1, "decisions": decisions}), flush=True)
            obs, rewards, terminated, truncated, info = env.step(np.asarray([action]), np.asarray(info["env_id"]))
            assert not truncated[0], "Duel truncated"
            if terminated[0]:
                for record in new_lines():
                    if record["type"] == "duel":
                        assert record["mismatch_total"] == 0, f"Differential mismatches: {record['mismatches'][:4]}"
                if found:
                    seen.add("duel ended")
                break
        positions = {p for p, _, _ in prompts}
        if label == "A" and {"prompt", "duel ended"} <= seen:
            seen.add("evidence")
        if label == "B" and {"prompt", "history", "duel ended"} <= seen and len(positions) >= 2:
            assert len({(a, c) for _, a, c in prompts}) == 1, "Prompts at different Deck positions give different rows"
            seen.add("evidence")
        if "evidence" in seen:
            break
    print(json.dumps({"seen": sorted(seen), "duels": duel + 1, "decisions": decisions, "prompts": len(prompts),
                      "positions": sorted({p for p, _, _ in prompts}),
                      "rows": sorted({(a, c) for _, a, c in prompts})[:1]}))
    sys.stdout.flush()
    os._exit(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fail-fast", action="store_true")
    parser.add_argument("--worker")
    parser.add_argument("--codes", type=Path)
    parser.add_argument("--deck", type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.codes, args.deck)
        return 0
    passed = failed = 0
    db = sqlite3.connect(DB)
    with tempfile.TemporaryDirectory(prefix="edison-deck-flip-") as tmp:
        tmp = Path(tmp)
        codes = tmp / "codes.txt"
        code_list(codes)
        for label, (name, expectation, cards, _) in CASES.items():
            print(f"\nEDISON RULE TEST 089{label} - {name}")
            print(f"Expected: {expectation}.")
            deck = tmp / f"{label}.ydk"
            audit = tmp / f"audit-{label}"
            audit.mkdir()
            try:
                write_deck(db, deck, cards)
                env = {**os.environ, "EDISON_PROMPT_AUDIT": str(audit), "EDISON_PROMPT_AUDIT_TRACE": "1"}
                command = [sys.executable, str(Path(__file__).resolve()), "--worker", label, "--codes", str(codes), "--deck", str(deck)]
                done = subprocess.run(command, cwd=ROOT / "scripts", env=env, capture_output=True, text=True, errors="replace", timeout=90)
                output = done.stdout + done.stderr
                body = "\n".join(l for l in output.splitlines() if not l.startswith(("Gym has", "Please upgrade", "Users of", "See the migration")))
                progress = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
                if label == "C":
                    assert done.returncode == -6, f"The worker did not abort (exit {done.returncode}): {body[-400:]}"
                    assert VOID_MARKER in body, f"The abort is not this prompt's: {body[-400:]}"
                    assert progress and "swap" in progress[-1]["seen"], "The abort came before any Creature Swap"
                    print(f"Observed: aborted in duel {progress[-1]['duels']} after {progress[-1]['decisions']} decisions; the log names select_effectyn.")
                else:
                    assert done.returncode == 0, f"Worker exited {done.returncode}: {body[-500:]}"
                    assert not any(m.lower() in body.lower() for m in MARKERS), f"Native diagnostic: {body[-500:]}"
                    result = progress[-1]
                    assert "evidence" in result["seen"], f"Never reached the prompt: {result}"
                    if label == "A":
                        print(f"Observed: reached in duel {result['duels']}; {result['decisions']} decisions passed the observation contract.")
                    else:
                        print(f"Observed: {result['prompts']} prompts in {result['duels']} duels, at real Deck positions {result['positions']}, all with identical rows.")
                print("RESULT: PASS")
                passed += 1
            except (AssertionError, RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
                print(f"RESULT: FAIL — {error}")
                failed += 1
                if args.fail_fast:
                    break
    print(f"\nSUMMARY: {passed} PASS, {failed} FAIL")
    return int(failed != 0)


if __name__ == "__main__":
    raise SystemExit(main())
