// edison_position: load a position from a transcribed game by replaying it from the opening as a script, with privileged
// control of what the Decks hold on top, then show it or ask the network and the search about it.
//
//   edison_position show --root R --registry F --script S [--code-list v2 --id-row-sha X] [--trace]
//   edison_position rank --root R --registry F --script S --net NAME=PATH=PARAMS_SHA --codes-sha C [--code-list v2 --id-row-sha X]
//                        [--budget N --depth N --max-candidates N --search-seed N --samples]
//   edison_position serve --root R --registry F [--code-list v2 --id-row-sha X]
//                        the script's ops one line at a time on stdin, plus state, snapshot, restore, drop, hash (see
//                        command_serve); for match_log.py, which tries options and backs up
//   edison_position rows --root R --registry F --script S --cuts N1,N2,... [--code-list v2 --id-row-sha X]
//                        the acting seat's observation at points of the script, for training rows (see command_rows)
//   edison_position differential ...   the loader's own acceptance test, see test_position.py
//   edison_position natural ...        a production duel's start order and a prefix of random moves, for the rank check
//   edison_position selftest ...       the loader's own unit checks on constructed duels, see command_selftest
//
// The working directory must hold ./script (run from the repository's scripts directory).
//
// A script is one op per line; '#' starts a comment. Before the first `play`:
//   decks NAME0 NAME1        the two Main Decks, by registry name. Seat 0 goes first and draws on turn 1 (Master Rule 1).
//   order SEAT CODE...       the top of SEAT's Main Deck at the start, top first; the rest follow in the list's own order.
//                            Each code must be one more copy the list holds. Default: the list's order, unshuffled. The
//                            opening hands are dealt from it: seat 0 draws 5 then 1 on turn 1, seat 1 draws 5.
//   seed N                   the duel's seeds, as production's seed_plus_env would make them (98000000-98099999 only).
//   discard_choice SEAT...   these seats choose their End Phase hand-size discard as an ordinary decision. Without the
//                            line the discard is random for both seats, as in every game the networks were trained on.
// Any time:
//   top SEAT CODE...         the next cards of SEAT's Deck, top first. Each code takes the topmost copy not yet taken; the
//                            rest keep their relative order. Refused when the Deck's order is held by anything (see
//                            reorder_refusal): a pending shuffle, a face-up Deck, a revealed place, a card whose place in
//                            the Deck is known because it was put there since the Deck's last shuffle, a pending prompt or
//                            operation that holds a Deck card. Partial: the codes given need not cover the Deck.
//   play INDEX [HEXROW]      take option INDEX of the pending decision. With HEXROW the row must be that option's, byte
//                            for byte, which pins a transcript to the options the engine offers.
// `seed N` has two meanings, by where it stands. Before the duel starts (before the first `top` or `play`, and in `serve`
// before the first line that starts it, see command_serve) it sets the start seed: N is production's seed_plus_env, and the
// duel's streams are the ones a natural duel of that seed would have; the last such line wins. After the start it reseeds both
// random streams from N (the core's and the environment's, as the determinizer reseeds a sampled world), for the step that
// follows. N is any number below 2^64 after the start.
// Numbers are decimal digits only. A card code above 2^32 - 1, a seat other than 0 or 1, a seed of 2^64 or more and an
// option index past the pending decision's options are refused, never wrapped.
// A refused line prints "SCRIPT line N: REFUSED: why" and exits 3.
//
// The two hashes (state_hash, table_hash) are stored by other tools: what they cover must not change. Both are built from
// board_sections, the privileged text of every place:
//   state_hash covers: whether the duel is done, the acting seat, the pending message type, the turn number, the turn player
//     and the phase; for each seat its life points; the hand in order, as codes with positions; each Monster Zone and each
//     Spell/Trap Zone by sequence, as codes with positions; the Graveyard in order, as codes; banished cards in order and the
//     Extra Deck in order, as codes with positions; the Main Deck's contents as a sorted multiset of codes; and the Main Deck
//     in order, codes with positions. After production deletes the core's duel at the end: only the winner, the win reason
//     and whether the duel was truncated.
//   table_hash covers the same, less the order of each Main Deck (its contents stay) and less the order of each hand (taken as
//     a sorted multiset of code/position), and mixes each section's name in as well.
//   Neither covers: which physical copy is where (card ids), materials attached under an Xyz monster, the chain and anything
//     in progress (processor units, pending prompts' options, targets), current ATK, DEF, Level and other changed stats,
//     counters, what an equip is equipped to, continuous effects and their once-per-turn use, whether the Normal Summon or a
//     set turn has been used, battle state (attacks declared, a monster that has attacked), revealed or public-knowledge marks,
//     the random streams, the environment's own bookkeeping (decision context, reveal keys, history rows), the public memory
//     and the repeat guards. Two states that differ only in those hash the same.
//
// Why this and not a board built through the core API (docs/edison-forward-model.md, "D. Construction fails"): the engine
// itself produces turn state, once-per-turn use, set turns, equips and chains when the game is replayed from its opening.
// The only things a transcript cannot give are the Deck order and the random stream, so those are the privileged inputs:
// `order` and `top` fix what the Decks hold, `seed` reseeds the random streams. Everything else is the engine's own play.
//
// The true duel here is built and stepped exactly as fm::Referee does it (fm_world.cpp): the same arena, the same guard,
// the message tap during every true step, capture_baseline at the start and before_true_step / after_true_step /
// note_public around each step. So TestAccess::open_on at the end hands the search what Referee::open_search would.
// Nothing on the network or search path reads hidden state: rank evaluates the acting seat's own observation and searches
// through a SearchWorld, which must deal before it can step.
#define FM_TEST_HOOKS
#include "fm_env.h"
#include "fm_world.cpp"
#include "pimc.h"

#include <sys/stat.h>

using namespace fm;

namespace {

[[noreturn]] void die(const std::string &what) {
  fflush(stdout);
  fprintf(stderr, "edison_position: %s\n", what.c_str());
  exit(2);
}

// A script line the loader will not run. It names the line and why, and the process exits 3.
struct Refused : std::runtime_error {
  int line;
  Refused(int at, const std::string &why) : std::runtime_error(why), line(at) {}
};

// ---------------------------------------------------------------- copied from tools/edison/search/edison_search.cpp
// (it has a main(), so it cannot be included; keep these in step with it)
std::map<std::string, std::string> g_registry;

std::vector<uint32_t> main_deck_of(const std::string &name) {
  auto path = g_registry.find(name);
  if (path == g_registry.end()) die("unknown deck " + name);
  std::ifstream in(path->second);
  if (!in) die("cannot read " + path->second);
  std::vector<uint32_t> codes;
  std::string line;
  bool in_main = false;
  while (std::getline(in, line)) {
    if (line.rfind("#main", 0) == 0) in_main = true;
    else if (!line.empty() && (line[0] == '#' || line[0] == '!')) in_main = false;
    else if (in_main && !line.empty() && line[0] >= '0' && line[0] <= '9') codes.push_back(static_cast<uint32_t>(std::stoul(line)));
  }
  if (codes.empty()) die("no Main Deck in " + path->second);
  return codes;
}

void load_registry(const std::string &path) {
  std::ifstream in(path);
  if (!in) die("cannot read " + path);
  std::string name, file;
  while (in >> name >> file) g_registry[name] = file;
}

struct CodeList {
  const char *file;
  int n_codes, unknown_row;
};

CodeList code_list_of(const std::string &name) {
  if (name == "v1") return {"tools/edison/learner/codes_v1.txt", 509, 0};
  if (name == "v2") return {"tools/edison/learner/codes_v2.txt", 4042, 1};
  die("--code-list wants v1 or v2");
}

std::map<std::string, std::unique_ptr<ednet::Net>> g_nets;

void load_net(const std::string &spec, const std::string &codes_sha, const CodeList &list, const std::string &id_row_sha) {
  size_t a = spec.find('='), b = spec.rfind('=');
  if (a == std::string::npos || b == a) die("--net wants NAME=PATH=PARAMS_SHA");
  std::string name = spec.substr(0, a), path = spec.substr(a + 1, b - a - 1), params = spec.substr(b + 1);
  ednet::Config shape{list.n_codes, 32, 64, 2, 4, 128};
  shape.unknown_row = list.unknown_row;
  ednet::Expect expect{params.c_str(), codes_sha.c_str(), shape};
  if (list.unknown_row) expect.id_row_sha256 = id_row_sha.c_str();
  auto holder = std::make_unique<ednet::Net>();
  const char *err = nullptr;
  if (!ednet::load(*holder, path.c_str(), expect, &err)) die("net " + name + ": " + err);
  g_nets[name] = std::move(holder);
}

// As actor.py's RepeatGuard: the key is the acting seat's observation, and tried options are skipped. The key is kept as a
// 128-bit digest of those bytes (two independent 64-bit hashes), not the 7 KB themselves, so that `serve` can copy the guards
// into every snapshot; a collision (about 2^-128 a pair) is the only way it could differ from the bytes.
struct RepeatGuard {
  std::map<std::string, std::set<int>> tried;
  long fires = 0;
  static std::string key_of(const Observation &o) {
    std::string key;
    key.reserve(ednet::kMaxRows * (ednet::kCardCols + ednet::kSelectionCols) + 128 + o.n_options * ednet::kActionCols);
    key.append(reinterpret_cast<const char *>(o.cards), ednet::kMaxRows * ednet::kCardCols);
    key.append(reinterpret_cast<const char *>(o.selection), ednet::kMaxRows * ednet::kSelectionCols);
    key.append(reinterpret_cast<const char *>(o.global), ednet::kGlobalCols);
    key.append(reinterpret_cast<const char *>(o.decision), ednet::kDecisionCols * 4);
    key.append(reinterpret_cast<const char *>(o.actions), o.n_options * ednet::kActionCols);
    uint64_t a = 0xcbf29ce484222325ULL, b = 0x9051ULL + key.size();
    for (unsigned char c : key) {
      a = (a ^ c) * 0x100000001b3ULL;
      b = fm::mix(b, c);
    }
    return std::string(reinterpret_cast<const char *>(&a), 8) + std::string(reinterpret_cast<const char *>(&b), 8);
  }
  std::vector<int> allowed(const std::string &key, int count) {
    auto &seen = tried[key];
    fires += !seen.empty();
    std::vector<int> out;
    for (int i = 0; i < count; ++i)
      if (!seen.count(i)) out.push_back(i);
    if (out.empty())
      for (int i = 0; i < count; ++i) out.push_back(i);
    return out;
  }
};

int best_allowed(const float *logits, const std::vector<int> &allowed) {
  int best = allowed.front();
  for (int option : allowed)
    if (logits[option] > logits[best]) best = option;
  return best;
}

std::string json_text(const std::string &s) {
  std::string out = "\"";
  for (char c : s) {
    if (c == '"' || c == '\\') out += '\\';
    if (static_cast<unsigned char>(c) >= 32) out += c;
  }
  return out + "\"";
}

std::string hex_row(const uint8_t *row, int size) {
  std::string out;
  char byte[3];
  for (int i = 0; i < size; ++i) {
    snprintf(byte, sizeof byte, "%02x", row[i]);
    out += byte;
  }
  return out;
}
// ---------------------------------------------------------------- end of the copy

// Environment members the loader must read or reseed. A pointer to a protected member, formed inside a derived class, is
// the language's own way in; nothing here is a search path.
struct EnvPeek : FmEnv {
  static std::mt19937 &gen(FmEnv *e) { return e->*(&EnvPeek::gen_); }
  static auto &revealed(FmEnv *e) { return e->*(&EnvPeek::revealed_); }
  static auto &bind_rank(FmEnv *e) { return e->*(&EnvPeek::deck_bind_rank_); }
  static auto &decision(FmEnv *e) { return e->*(&EnvPeek::decision_); }
  static auto &ms_specs(FmEnv *e) { return e->*(&EnvPeek::ms_specs_); }
  static auto &loaded_main(FmEnv *e, int p) { return p == 0 ? e->*(&EnvPeek::main_deck0_) : e->*(&EnvPeek::main_deck1_); }
};

// ---------------------------------------------------------------- the true duel, as fm::Referee keeps it
// The engine failed inside a true step: the duel is whatever the failure left.
struct DuelVoid : std::runtime_error {
  using std::runtime_error::runtime_error;
};

bool relative_order_changed(const card_vector &before, const card_vector &after);

struct Duel {
  FmEnv *env = nullptr;
  PublicMemory memory;
  WorldBaseline baseline;
  TapContext tap{};
  bool encoded = false;
  // Per seat, the Deck cards whose place is known: each arrived in the Deck (put on top or at the bottom, from anywhere) after
  // the Deck's last shuffle, so a player saw where it went. `top` must not move one. A step that changes the relative order
  // of the cards present before and after it is a shuffle and forgets them all, together with the cards that arrived in it.
  // Not order-dependent engine state: the loader's own bookkeeping, kept with the duel's snapshots.
  std::set<card *> placed[2];

  void note_placed(const card_vector before[2]) {
    if (!env->started()) return;
    for (int p = 0; p < 2; ++p) {
      const card_vector &after = env->core()->game_field->player[p].list_main;
      std::set<card *> now(after.begin(), after.end());
      if (relative_order_changed(before[p], after)) {
        placed[p].clear();
        continue;
      }
      for (auto it = placed[p].begin(); it != placed[p].end();) it = now.count(*it) ? std::next(it) : placed[p].erase(it);
      std::set<card *> was(before[p].begin(), before[p].end());
      for (card *c : after)
        if (!was.count(c)) placed[p].insert(c);
    }
  }

  // Referee::Impl::call: the tap is on for every true step, and a failure stops the duel.
  void call(const std::function<void()> &work) {
    g_message_tap = on_core_messages;
    g_message_tap_context = &tap;
    VoidReason reason = guarded(work);
    g_message_tap = nullptr;
    if (reason != VoidReason::kNone) throw DuelVoid(std::string("the true duel failed: ") + g_last_message);
  }
  int count() const { return static_cast<int>(env->actions().size()); }
  Observation observe() {
    Observation out;
    call([&] { env->encode(); });
    encoded = true;
    fill_observation(env, &out);
    return out;
  }
  // Referee::play.
  void play(int option) {
    FmEnv *e = env;
    if (option < 0 || option >= count()) throw std::out_of_range("no such option");
    RowMarker marker = before_true_step(e, memory, option);
    bool was_encoded = encoded;
    card_vector decks[2] = {e->core()->game_field->player[0].list_main, e->core()->game_field->player[1].list_main};
    call([&] {
      if (!was_encoded) e->stamp();
      e->step(option);
    });
    encoded = false;
    after_true_step(e, memory, marker);
    if (!e->done()) note_public(e, memory);
    note_placed(decks);
  }
};

bool g_arena_ready = false;

// Everything Referee's constructor does before the reset. Clearing the arena drops any earlier duel of this process; the
// differential keeps its natural duel there and builds the scripted one beside it.
FmEnv *new_true_env(const std::string &deck0, const std::string &deck1, uint64_t seed_plus_env, bool clear = true) {
  if (!g_arena_ready) {
    g_use_arena = true;
    arm_watchdog();
    g_arena_ready = true;
  }
  if (clear) arena_clear();
  (void)spec_for_decks(deck0, deck1, static_cast<int>(seed_plus_env));
  Scope arena(true);
  void *mem = malloc(sizeof(FmEnv));
  return new (mem) FmEnv(spec_for_decks(deck0, deck1, static_cast<int>(seed_plus_env)), env_seed_of(seed_plus_env));
}

void finish_start(Duel &d) {
  capture_baseline(d.env, d.baseline);
  if (!d.env->done()) note_public(d.env, d.memory);
}

// A production start, exactly Referee(deck0, deck1, seed_plus_env).
void start_production(Duel &d, const std::string &deck0, const std::string &deck1, uint64_t seed_plus_env) {
  d = Duel();
  d.env = new_true_env(deck0, deck1, seed_plus_env);
  d.tap = {d.env, &d.memory};
  d.call([&] { d.env->reset(); });
  finish_start(d);
}

// The same, with the Main Decks in the caller's order (top first) instead of production's shuffle. The streams are those
// production's seed_plus_env would give: the core's from the same duel seed, and the environment's stream advanced past the
// draw production's reset() takes for that seed. So with production's own order this is production's duel, draw for draw.
void start_rigged(Duel &d, const std::string &deck0, const std::string &deck1, uint64_t seed_plus_env, const std::vector<uint32_t> top_first[2], bool clear = true) {
  d = Duel();
  d.env = new_true_env(deck0, deck1, seed_plus_env, clear);
  d.tap = {d.env, &d.memory};
  uint32_t deck_seed = 0, duel_seed = 0;
  FmEnv::production_seeds(env_seed_of(seed_plus_env), deck_seed, duel_seed);
  // The core adds each new Deck card on top, so production loads bottom first.
  std::vector<uint32_t> loaded[2] = {{top_first[0].rbegin(), top_first[0].rend()}, {top_first[1].rbegin(), top_first[1].rend()}};
  d.call([&] {
    d.env->reset_rigged(duel_seed, loaded[0], loaded[1], deck0, deck1);
    (void)EnvPeek::gen(d.env)();
  });
  finish_start(d);
}

// What production's start put in each Main Deck, top first.
std::vector<uint32_t> start_order(FmEnv *e, int seat) {
  const auto &loaded = EnvPeek::loaded_main(e, seat);
  return {loaded.rbegin(), loaded.rend()};
}

// ---------------------------------------------------------------- privileged Deck order
// list_main's back is the top: the core draws from the back, and new_card / SEQ_DECKTOP push there.
std::vector<card *> deck_top_first(FmEnv *e, int seat) {
  auto &deck = e->core()->game_field->player[seat].list_main;
  return {deck.rbegin(), deck.rend()};
}

// Spec text names a Deck card when it is digits, after an optional 'o' for the other seat (ygopro.h ls_to_spec).
int deck_spec_seat(const std::string &spec, int to_play) {
  if (spec.empty()) return -1;
  bool other = spec[0] == 'o';
  size_t at = other ? 1 : 0;
  if (at >= spec.size() || !std::isdigit(static_cast<unsigned char>(spec[at]))) return -1;
  return other ? 1 - to_play : to_play;
}

// references_hidden's label scan (fm_deal.h, which is its own copy to keep), less what it refuses on for a deal and a
// permutation need not. A deal swaps which card an object is, so every pointer to a moved object goes stale. A permutation
// keeps every object, as the core's own shuffle does, so a pointer still names the card it took: the danger is only an
// operation under way that took a card for its place, which a `top` would then contradict. So a label refuses only while its
// effect is running (a processor unit holds it, or it is the triggering effect of a link in the current chain). Seen in the
// differential: Swap Frog's Summon procedure labels the card it discards and keeps it after the Summon, and Gladiator Beast
// Darius's leave-the-field effect labels the monster it Summoned; once either card was shuffled back into the Deck every
// `top` refused over a stale label for the rest of the game.
bool live_label_on(FmEnv *e, const HiddenSet &hidden) {
  duel *d = e->core();
  auto &core = d->game_field->core;
  auto running = [&](effect *peffect) {
    for (const auto *units : {&core.units, &core.subunits})
      for (const auto &unit : *units)
        if (unit.peffect == peffect) return true;
    for (const auto &ch : core.current_chain)
      if (ch.triggering_effect == peffect) return true;
    return false;
  };
  Scope arena(true);
  lua_State *L = d->lua->current_state;
  for (effect *peffect : d->effects) {
    if (!peffect->label_object) continue;
    luaL_checkstack(L, 1, nullptr);
    lua_rawgeti(L, LUA_REGISTRYINDEX, peffect->label_object);
    void **object = static_cast<void **>(lua_touserdata(L, -1));
    void *held = object ? *object : nullptr;
    lua_pop(L, 1);
    if (!held || held == peffect->get_handler() || d->groups.count(static_cast<group *>(held))) continue;
    if (d->effects.count(static_cast<effect *>(held))) {
      card *handler = static_cast<effect *>(held)->get_handler();
      if (hidden.has(handler) && handler != peffect->get_handler() && running(peffect)) {
        snprintf(g_reference_detail, sizeof g_reference_detail, "effect of %u code %u labels an effect of card %u", peffect->get_handler()->data.code, peffect->code,
                 handler->data.code);
        return true;
      }
      continue;
    }
    if (!hidden.has(held)) continue;
    if (running(peffect)) {
      snprintf(g_reference_detail, sizeof g_reference_detail, "effect of %u code %u labels card %u", peffect->get_handler()->data.code, peffect->code,
               static_cast<card *>(held)->data.code);
      return true;
    }
  }
  return false;
}

// Why the Deck of `seat` may not change to `wanted` (top first) now, or empty if it may. Only cards whose place changes
// count: an order already in place is no change and never refused. Every piece of state found to depend on Deck order is
// either moved along by the core's own renumbering or refuses here:
//   - card sequence numbers: renumbered as field::shuffle does (reset_sequence), list index = sequence;
//   - a face-up or reversed Deck: its top shows, so moving it would show another card;
//   - a pending shuffle (shuffle_deck_check): the engine would shuffle over the order next step;
//   - the environment's reveal keys (viewer:controller:location:sequence), which pin a Deck slot to a seen card;
//   - a card put in the Deck since its last shuffle (Duel::placed), whose place a player saw, though nothing revealed it;
//   - the pending prompt's own-Deck options, bound by real sequence (deck_bind_rank_, specs in actions, decision context,
//     multi-select specs), and the core's candidates, sorted with ties broken by Deck position;
//   - any pointer the pending operation holds into the Deck (fm_deal.h references_hidden: chains, processor units, script
//     groups, and the label of an effect that is running), such as the top card an effect is about to Summon.
// Not order-dependent, and untouched: PublicMemory (it forgets every Deck card at each decision, by cardid), WorldBaseline
// (by cardid), cardids and effect ids (they stay on the object, as through a real shuffle), and the observation, whose
// hidden Deck rows carry no identity.
std::string reorder_refusal(Duel &d, int seat, const std::vector<card *> &wanted, std::vector<card *> *moved) {
  FmEnv *e = d.env;
  field *f = e->core()->game_field;
  auto now = deck_top_first(e, seat);
  moved->clear();
  for (size_t i = 0; i < now.size(); ++i)
    if (now[i] != wanted[i]) moved->push_back(now[i]);
  if (moved->empty()) return "";
  if (f->core.deck_reversed) return "the Deck is reversed";
  for (card *c : *moved)
    if (c->current.position & POS_FACEUP) return "a face-up Deck card would move";
  if (f->core.shuffle_deck_check[seat]) return "a Deck shuffle is pending, which would undo the order: put this after the next play";
  std::set<int> moved_sequences;
  for (card *c : *moved) moved_sequences.insert(c->current.sequence);
  for (const auto &key : EnvPeek::revealed(e)) {
    int viewer = 0, controller = 0, location = 0, sequence = 0;
    if (sscanf(key.c_str(), "%d:%d:%d:%d", &viewer, &controller, &location, &sequence) == 4 && controller == seat && location == LOCATION_DECK &&
        moved_sequences.count(sequence))
      return "a Deck card a player has been shown would move";
  }
  for (card *c : *moved)
    if (d.placed[seat].count(c)) return "a Deck card whose place is known (put there since the Deck's last shuffle) would move";
  int to_play = e->to_play();
  if (to_play == seat && !EnvPeek::bind_rank(e).empty()) return "the pending prompt offers Deck cards";
  std::vector<std::string> specs;
  for (const auto &a : e->actions()) specs.push_back(a.spec_);
  auto &context = EnvPeek::decision(e);
  for (const auto *list : {&context.candidates, &context.selected, &context.mandatory}) specs.insert(specs.end(), list->begin(), list->end());
  // The environment never clears its multi-select specs, so they bind only while a multi-select is live.
  if (e->ms_index() != -1) specs.insert(specs.end(), EnvPeek::ms_specs(e).begin(), EnvPeek::ms_specs(e).end());
  for (const auto &spec : specs)
    if (deck_spec_seat(spec, to_play) == seat) return "the pending prompt offers or binds Deck cards";
  // references_hidden may grow Lua's stack. A rollback keeps the true duel's memory as if it had never looked.
  static Snapshot before;
  snapshot_take(before);
  bool held = references_hidden(e, HiddenSet(*moved));
  std::string kind = g_reference_kind;
  bool label = kind == "label object" || kind == "label effect";
  if (held && label) held = live_label_on(e, HiddenSet(*moved));
  if (held && label) kind = "label of a running effect: " + std::string(g_reference_detail);
  snapshot_restore(before);
  if (held) return "the pending operation holds a Deck card (" + kind + ")";
  return "";
}

// Puts `wanted` (top first) in place as the core's own shuffle leaves a Deck: the same objects, renumbered by index.
void apply_order(Duel &d, int seat, const std::vector<card *> &wanted) {
  auto &deck = d.env->core()->game_field->player[seat].list_main;
  for (size_t i = 0; i < deck.size(); ++i) {
    deck[i] = wanted[deck.size() - 1 - i];
    deck[i]->current.sequence = static_cast<uint8>(i);
  }
}

// `top`: these codes on top in this order, the rest in their relative order. Each code takes its topmost copy not yet
// taken, so codes already on top in this order move nothing.
std::string top_by_codes(FmEnv *e, int seat, const std::vector<uint32_t> &codes, std::vector<card *> *wanted) {
  auto now = deck_top_first(e, seat);
  std::vector<bool> taken(now.size(), false);
  wanted->clear();
  for (uint32_t code : codes) {
    size_t i = 0;
    while (i < now.size() && (taken[i] || now[i]->data.code != code)) ++i;
    if (i == now.size()) return "the Deck does not hold another " + std::to_string(code);
    taken[i] = true;
    wanted->push_back(now[i]);
  }
  for (size_t i = 0; i < now.size(); ++i)
    if (!taken[i]) wanted->push_back(now[i]);
  return "";
}

// ---------------------------------------------------------------- privileged views
const char *phase_name(int phase) {
  switch (phase) {
    case PHASE_DRAW: return "draw";
    case PHASE_STANDBY: return "standby";
    case PHASE_MAIN1: return "main1";
    case PHASE_BATTLE_START: case PHASE_BATTLE_STEP: case PHASE_DAMAGE: case PHASE_DAMAGE_CAL: case PHASE_BATTLE: return "battle";
    case PHASE_MAIN2: return "main2";
    case PHASE_END: return "end";
  }
  return "?";
}

// Every zone as text, by seat and zone: codes, positions and sequences, life points, turn and phase. Two duels in one
// position give equal text. Deck order is a section of its own, so a caller can leave it out.
std::vector<std::pair<std::string, std::string>> board_sections(FmEnv *e) {
  std::vector<std::pair<std::string, std::string>> out;
  char head[160];
  if (!e->started()) {  // production deletes the core's duel when the game ends: only the result is left
    snprintf(head, sizeof head, "over winner %d reason %d truncated %d", e->reported_winner(), e->reported_win_reason(), int(e->truncated()));
    out.push_back({"turn", head});
    return out;
  }
  field *f = e->core()->game_field;
  snprintf(head, sizeof head, "done %d to_play %d msg %d turn %d turn_player %d phase %d", int(e->done()), e->to_play(), e->msg(), int(f->infos.turn_id), int(f->infos.turn_player),
           int(f->infos.phase));
  out.push_back({"turn", head});
  for (int p = 0; p < 2; ++p) {
    auto &pl = f->player[p];
    std::string s = std::to_string(pl.lp);
    out.push_back({"seat" + std::to_string(p) + " life points", s});
    auto list = [&](const card_vector &v, bool position) {
      std::string t;
      for (card *c : v) t += std::to_string(c->data.code) + (position ? "/" + std::to_string(int(c->current.position)) : "") + " ";
      return t;
    };
    auto zone = [&](const card_vector &v) {
      std::string t;
      for (size_t i = 0; i < v.size(); ++i)
        if (v[i]) t += std::to_string(i) + ":" + std::to_string(v[i]->data.code) + "/" + std::to_string(int(v[i]->current.position)) + " ";
      return t;
    };
    out.push_back({"seat" + std::to_string(p) + " hand", list(pl.list_hand, true)});
    out.push_back({"seat" + std::to_string(p) + " monster zones", zone(pl.list_mzone)});
    out.push_back({"seat" + std::to_string(p) + " spell/trap zones", zone(pl.list_szone)});
    out.push_back({"seat" + std::to_string(p) + " graveyard", list(pl.list_grave, false)});
    out.push_back({"seat" + std::to_string(p) + " banished", list(pl.list_remove, true)});
    out.push_back({"seat" + std::to_string(p) + " extra deck", list(pl.list_extra, true)});
    std::vector<uint32_t> codes;
    for (card *c : pl.list_main) codes.push_back(c->data.code);
    std::sort(codes.begin(), codes.end());
    std::string multiset;
    for (uint32_t code : codes) multiset += std::to_string(code) + " ";
    out.push_back({"seat" + std::to_string(p) + " deck contents", multiset});
    out.push_back({"seat" + std::to_string(p) + " deck order", list(pl.list_main, true)});
  }
  return out;
}

uint64_t state_hash(FmEnv *e) {
  uint64_t h = 0x9051;
  for (const auto &kv : board_sections(e))
    for (char c : kv.second) h = fm::mix(h, static_cast<unsigned char>(c));
  return h;
}

// The same sections less what a game record cannot fix: the order of the Decks below what was drawn (their contents stay)
// and the order of the hands (each hand is taken as a sorted multiset). Two duels that a log cannot tell apart agree here.
uint64_t table_hash(FmEnv *e) {
  uint64_t h = 0x7ab1e;
  for (auto kv : board_sections(e)) {
    const std::string &name = kv.first;
    if (name.size() > 10 && name.compare(name.size() - 10, 10, "deck order") == 0) continue;
    if (name.size() > 4 && name.compare(name.size() - 4, 4, "hand") == 0) {
      std::istringstream in(kv.second);
      std::vector<std::string> items;
      std::string w;
      while (in >> w) items.push_back(w);
      std::sort(items.begin(), items.end());
      kv.second.clear();
      for (const auto &item : items) kv.second += item + " ";
    }
    for (char c : name) h = fm::mix(h, static_cast<unsigned char>(c));
    for (char c : kv.second) h = fm::mix(h, static_cast<unsigned char>(c));
  }
  return h;
}

std::string hex64(uint64_t v) {
  char text[20];
  snprintf(text, sizeof text, "%016llx", static_cast<unsigned long long>(v));
  return text;
}

std::string codes_json(const card_vector &v, bool top_first) {
  std::string out = "[";
  for (size_t i = 0; i < v.size(); ++i) out += (i ? "," : "") + std::to_string(v[top_first ? v.size() - 1 - i : i]->data.code);
  return out + "]";
}

// The transcriber's check against the video. Privileged: it shows every hidden card.
std::string board_json(FmEnv *e) {
  if (!e->started()) return "null";
  field *f = e->core()->game_field;
  std::string out = "{\"turn\":" + std::to_string(f->infos.turn_id) + ",\"turn_player\":" + std::to_string(f->infos.turn_player) + ",\"phase\":" + json_text(phase_name(f->infos.phase)) +
                    ",\"lp\":[" + std::to_string(f->player[0].lp) + "," + std::to_string(f->player[1].lp) + "],\"seats\":[";
  for (int p = 0; p < 2; ++p) {
    auto &pl = f->player[p];
    auto face = [](card *c) { return std::string(c->current.position & POS_FACEUP ? "true" : "false"); };
    std::string hand = "[", monsters = "[", spells = "[", banished = "[", extra = "[";
    for (card *c : pl.list_hand) hand += std::string(hand.size() > 1 ? "," : "") + "{\"code\":" + std::to_string(c->data.code) + ",\"face_up\":" + face(c) + "}";
    for (size_t i = 0; i < pl.list_mzone.size(); ++i) {
      card *c = pl.list_mzone[i];
      if (!c) continue;
      int attack = -1, defense = -1;
      guarded([&] {
        attack = c->get_attack();
        defense = c->get_defense();
      });
      monsters += std::string(monsters.size() > 1 ? "," : "") + "{\"sequence\":" + std::to_string(i) + ",\"code\":" + std::to_string(c->data.code) + ",\"position\":" +
                  std::to_string(c->current.position) + ",\"face_up\":" + face(c) + ",\"attack\":" + std::to_string(attack) + ",\"defense\":" + std::to_string(defense) + "}";
    }
    for (size_t i = 0; i < pl.list_szone.size(); ++i) {
      card *c = pl.list_szone[i];
      if (!c) continue;
      spells += std::string(spells.size() > 1 ? "," : "") + "{\"sequence\":" + std::to_string(i) + ",\"code\":" + std::to_string(c->data.code) + ",\"position\":" +
                std::to_string(c->current.position) + ",\"face_up\":" + face(c) + "}";
    }
    for (card *c : pl.list_remove) banished += std::string(banished.size() > 1 ? "," : "") + "{\"code\":" + std::to_string(c->data.code) + ",\"face_up\":" + face(c) + "}";
    int extra_count = 0;
    for (card *c : pl.list_extra) {
      ++extra_count;
      if (c->current.position & POS_FACEUP) extra += std::string(extra.size() > 1 ? "," : "") + std::to_string(c->data.code);
    }
    out += std::string(p ? "," : "") + "{\"hand\":" + hand + "],\"monsters\":" + monsters + "],\"spells\":" + spells + "],\"graveyard\":" + codes_json(pl.list_grave, false) +
           ",\"banished\":" + banished + "],\"extra_count\":" + std::to_string(extra_count) + ",\"extra_face_up\":" + extra + "],\"deck_count\":" +
           std::to_string(pl.list_main.size()) + ",\"deck\":" + codes_json(pl.list_main, true) + "}";
  }
  return out + "]}";
}

std::string rows_json(const Observation &o) {
  std::string out = "[";
  for (int i = 0; i < o.n_options; ++i) out += std::string(i ? "," : "") + "\"" + hex_row(o.actions + i * ednet::kActionCols, ednet::kActionCols) + "\"";
  return out + "]";
}

// ---------------------------------------------------------------- the script
std::vector<std::string> words_of(std::string line) {
  size_t hash = line.find('#');
  if (hash != std::string::npos) line.resize(hash);
  std::istringstream in(line);
  std::vector<std::string> words;
  std::string w;
  while (in >> w) words.push_back(w);
  return words;
}

// A decimal number no larger than `most`: digits only, no sign, nothing that would wrap. False otherwise.
bool parse_number(const std::string &w, uint64_t most, uint64_t *out) {
  if (w.empty() || w.find_first_not_of("0123456789") != std::string::npos) return false;
  uint64_t v = 0;
  for (char c : w) {
    uint64_t digit = static_cast<uint64_t>(c - '0');
    if (digit > most || v > (most - digit) / 10) return false;
    v = v * 10 + digit;
  }
  *out = v;
  return true;
}

uint32_t code_word(const std::string &w, int line) {
  uint64_t v = 0;
  if (!parse_number(w, UINT32_MAX, &v)) throw Refused(line, "not a card code: " + w + (w.find_first_not_of("0123456789") == std::string::npos && !w.empty() ? " (out of range)" : ""));
  return static_cast<uint32_t>(v);
}

int seat_word(const std::string &w, int line) {
  if (w != "0" && w != "1") throw Refused(line, "a seat is 0 or 1, not " + w);
  return w[0] - '0';
}

struct Runner {
  static constexpr uint64_t kDefaultSeed = 98000000;
  std::string deck[2];
  bool have_decks = false, order_given[2] = {false, false};
  std::vector<uint32_t> order[2];
  uint64_t start_seed = kDefaultSeed;
  Duel duel;
  uint8_t discard_choice = 0;
  bool discard_choice_given = false;
  bool started = false, trace = false, share_arena = false;
  RepeatGuard guards[2];
  long own_decisions[2] = {0, 0};
  int decision = 0, line_no = 0;
  std::string seed_kind;  // what the last `seed` line did: "start" (set the start seed) or "reseed"

  void start(int line) {
    if (started) return;
    if (!have_decks) throw Refused(line, "no decks line before the duel starts");
    for (int p = 0; p < 2; ++p)
      if (!order_given[p]) order[p] = ygopro::main_decks_.at(deck[p]);
    start_rigged(duel, deck[0], deck[1], start_seed, order, !share_arena);
    duel.env->set_choose_end_discard(discard_choice);
    started = true;
  }

  void exec(const std::string &text) {
    int line = ++line_no;
    auto w = words_of(text);
    if (w.empty()) return;
    const std::string &op = w[0];
    if (op == "decks") {
      if (started || have_decks) throw Refused(line, "decks must come once, before the duel starts");
      if (w.size() != 3) throw Refused(line, "decks wants two list names");
      for (int p = 0; p < 2; ++p)
        if (!ygopro::main_decks_.count(w[1 + p])) throw Refused(line, "the registry has no list " + w[1 + p]);
      deck[0] = w[1], deck[1] = w[2], have_decks = true;
    } else if (op == "order") {
      if (started) throw Refused(line, "order must come before the duel starts");
      if (!have_decks) throw Refused(line, "order needs a decks line first");
      if (w.size() < 2) throw Refused(line, "order wants a seat and codes");
      int seat = seat_word(w[1], line);
      if (order_given[seat]) throw Refused(line, "a second order for seat " + w[1]);
      // The codes given go on top in that order, the rest follow in the list's own order. The result must be the list.
      std::vector<uint32_t> rest = ygopro::main_decks_.at(deck[seat]), top;
      for (size_t i = 2; i < w.size(); ++i) {
        uint32_t code = code_word(w[i], line);
        auto at = std::find(rest.begin(), rest.end(), code);
        if (at == rest.end()) throw Refused(line, "seat " + w[1] + "'s list " + deck[seat] + " does not hold another " + w[i] + ": an order must be exactly the list");
        rest.erase(at);
        top.push_back(code);
      }
      top.insert(top.end(), rest.begin(), rest.end());
      order[seat] = top;
      order_given[seat] = true;
    } else if (op == "discard_choice") {
      if (started || discard_choice_given) throw Refused(line, "discard_choice must come once, before the duel starts");
      if (w.size() < 2 || w.size() > 3) throw Refused(line, "discard_choice wants one or two seats");
      uint8_t seats = 0;
      for (size_t i = 1; i < w.size(); ++i) seats |= static_cast<uint8_t>(1 << seat_word(w[i], line));
      discard_choice = seats, discard_choice_given = true;
    } else if (op == "seed") {
      uint64_t n = 0;
      if (w.size() != 2 || !parse_number(w[1], UINT64_MAX, &n)) throw Refused(line, "seed wants one number below 2^64");
      if (!started) {
        start_seed = n;  // production's seed_plus_env: the streams a natural duel of this seed would have
        seed_kind = "start";
        return;
      }
      if (duel.env->done()) throw Refused(line, "the duel is over");
      // As the determinizer reseeds a sampled world (fm_deal.h): the core's stream and the environment's.
      uint64_t x = n;
      uint32_t core_seed = static_cast<uint32_t>(splitmix(x)), env_seed = static_cast<uint32_t>(splitmix(x));
      DealAccess::reseed(duel.env, core_seed, env_seed);
      seed_kind = "reseed";
    } else if (op == "top") {
      // The line is read whole before anything can start the duel: a refused line starts nothing.
      if (w.size() < 3) throw Refused(line, "top wants a seat and codes");
      int seat = seat_word(w[1], line);
      std::vector<uint32_t> codes;
      for (size_t i = 2; i < w.size(); ++i) codes.push_back(code_word(w[i], line));
      start(line);
      if (duel.env->done()) throw Refused(line, "the duel is over");
      std::vector<card *> wanted, moved;
      std::string why = top_by_codes(duel.env, seat, codes, &wanted);
      if (why.empty()) why = reorder_refusal(duel, seat, wanted, &moved);
      if (!why.empty()) throw Refused(line, "top: " + why);
      apply_order(duel, seat, wanted);
    } else if (op == "play") {
      uint64_t index = 0;
      if (w.size() < 2 || w.size() > 3 || w[1].find_first_not_of("0123456789") != std::string::npos || w[1].empty())
        throw Refused(line, "play wants an option index and an optional hex row");
      if (!parse_number(w[1], INT32_MAX, &index)) throw Refused(line, "option " + w[1] + " is out of range");
      start(line);
      if (duel.env->done()) throw Refused(line, "the duel is over");
      int option = static_cast<int>(index), count = duel.count(), seat = duel.env->to_play();
      if (option >= count) throw Refused(line, "option " + w[1] + " of " + std::to_string(count));
      // As edison_search rank rebuilds the guard: the acting seat's observation is the key when it has a choice.
      if (count > 1 || w.size() == 3) {
        Observation obs = duel.observe();
        std::string row = hex_row(obs.actions + option * ednet::kActionCols, ednet::kActionCols);
        if (w.size() == 3 && row != w[2]) throw Refused(line, "option " + w[1] + " is " + row + ", not " + w[2]);
        if (count > 1) guards[seat].tried[RepeatGuard::key_of(obs)].insert(option);
      }
      duel.play(option);
      ++own_decisions[seat];
      ++decision;
      if (trace) printf("%s\n", summary_json().c_str());
    } else {
      throw Refused(line, "unknown operation " + op);
    }
  }

  // The decision as the acting seat sees it, and where it stands.
  std::string summary_json() {
    FmEnv *e = duel.env;
    std::string out = "{\"line\":" + std::to_string(line_no) + ",\"decision\":" + std::to_string(decision);
    if (e->done()) return out + ",\"status\":\"OVER\",\"winner\":" + std::to_string(e->reported_winner()) + ",\"truncated\":" + (e->truncated() ? "true" : "false") + "}";
    Observation obs = duel.observe();
    field *f = e->core()->game_field;
    return out + ",\"status\":\"OK\",\"seat\":" + std::to_string(e->to_play()) + ",\"msg\":" + json_text(ygopro::msg_to_string(e->msg())) + ",\"turn\":" + std::to_string(f->infos.turn_id) +
           ",\"phase\":" + json_text(phase_name(f->infos.phase)) + ",\"options\":" + rows_json(obs) + "}";
  }
};

std::vector<std::string> read_script(const std::string &path) {
  std::ifstream in(path);
  if (!in) die("cannot read " + path);
  std::vector<std::string> lines;
  std::string line;
  while (std::getline(in, line)) lines.push_back(line);
  return lines;
}

void run_script(Runner &r, const std::string &path) {
  auto lines = read_script(path);
  try {
    for (const auto &line : lines) r.exec(line);
    r.start(r.line_no);
  } catch (const Refused &refused) {
    fflush(stdout);
    fprintf(stderr, "edison_position: %s line %d: REFUSED: %s\n", path.c_str(), refused.line, refused.what());
    exit(3);
  }
}

int command_show(std::map<std::string, std::string> &args) {
  Runner r;
  r.trace = args.count("trace") != 0;
  run_script(r, args.at("script"));
  std::string text = r.summary_json();
  text.pop_back();
  char hash[40];
  snprintf(hash, sizeof hash, "%016llx", static_cast<unsigned long long>(state_hash(r.duel.env)));
  text += ",\"decks\":[" + json_text(r.deck[0]) + "," + json_text(r.deck[1]) + "],\"state_hash\":\"" + hash + "\",\"table_hash\":\"" + hex64(table_hash(r.duel.env)) +
          "\",\"board\":" + board_json(r.duel.env) + "}";
  printf("%s\n", text.c_str());
  return 0;
}

// As edison_search rank, at the script's last decision.
int command_rank(std::map<std::string, std::string> &args) {
  if (g_nets.size() != 1) die("rank wants exactly one --net");
  const ednet::Net &net = *g_nets.begin()->second;
  ednet::Scratch scratch;
  const char *err = nullptr;
  if (!ednet::create_scratch(scratch, net.config, &err)) die(err);
  Runner r;
  run_script(r, args.at("script"));
  Duel &duel = r.duel;
  if (duel.env->done()) {
    printf("{\"status\":\"OVER\",\"winner\":%d,\"truncated\":%s}\n", duel.env->reported_winner(), duel.env->truncated() ? "true" : "false");
    return 0;
  }
  DealAssumption assumption[2];
  assumption[0].opponent_main = main_deck_of(r.deck[1]);
  assumption[1].opponent_main = main_deck_of(r.deck[0]);
  int seat = duel.env->to_play();
  int count = duel.count();
  Observation obs = duel.observe();
  ednet::RawObs raw = pimc::to_raw(obs);
  float value = 0;
  const float *logits = nullptr;
  int verdict = ednet::evaluate_full(net, scratch, raw, true, &value, &logits);
  if (verdict != ednet::kOk) die("network refused the observation: status " + std::to_string(verdict));
  std::vector<float> root(logits, logits + count);
  std::vector<std::string> rows;
  for (int i = 0; i < count; ++i) rows.push_back(hex_row(obs.actions + i * ednet::kActionCols, ednet::kActionCols));
  std::vector<int> allowed = r.guards[seat].allowed(RepeatGuard::key_of(obs), count);
  pimc::Config config;
  config.budget = args.count("budget") ? std::stoi(args["budget"]) : 512;
  config.depth = args.count("depth") ? std::stoi(args["depth"]) : 16;
  config.max_candidates = args.count("max-candidates") ? std::stoi(args["max-candidates"]) : 0;
  config.margin_z = 1.0;
  config.halving = false;
  config.seed = args.count("search-seed") ? std::strtoull(args["search-seed"].c_str(), nullptr, 10) : 1;
  config.keep_samples = args.count("samples") != 0;
  // Referee::open_search, on this duel: the same memory, baseline and arena root.
  std::shared_ptr<void> holder;
  auto world = TestAccess::open_on(duel.env, duel.memory, duel.baseline, seat, holder);
  pimc::Result result = pimc::search(*world, net, scratch, root.data(), allowed, assumption[seat], config, static_cast<uint64_t>(r.own_decisions[seat]));
  world.reset();
  std::string text = "{\"status\":\"OK\",\"seat\":" + std::to_string(seat) + ",\"decision\":" + std::to_string(r.decision) + ",\"chosen\":" + std::to_string(result.chosen) +
                     ",\"greedy\":" + std::to_string(result.greedy) + ",\"compared\":" + std::to_string(result.compared) + ",\"fell_back\":" + (result.fell_back ? "true" : "false");
  char number[260];
  snprintf(number, sizeof number, ",\"network_value\":%.17g,\"gain\":%.17g,\"gain_error\":%.17g,\"paired\":%d", value, result.gain, result.gain_error, result.paired);
  text += number;
  const auto &c = result.counters;
  snprintf(number, sizeof number, ",\"deals_ok\":%ld,\"deals_refused\":%ld,\"rollouts\":%ld,\"worlds_void\":%ld,\"truncated\":%ld,\"net_errors\":%ld", c.deals_ok, c.deals_refused,
           c.rollouts, c.worlds_void, c.truncated, c.net_errors);
  text += number;
  text += ",\"options\":[";
  for (int i = 0; i < count; ++i) {
    const auto &o = result.options[i];
    snprintf(number, sizeof number, "{\"option\":%d,\"logit\":%.9g,\"deals\":%d,\"mean\":%.17g,\"error\":%.17g,\"row\":\"%s\"}", i, o.logit, o.deals, o.mean, o.error, rows[i].c_str());
    std::string item = number;
    if (config.keep_samples) {
      item.pop_back();
      item += ",\"samples\":[";
      for (size_t k = 0; k < o.samples.size(); ++k) {
        snprintf(number, sizeof number, "%s%.17g", k ? "," : "", o.samples[k]);
        item += number;
      }
      item += "]}";
    }
    text += (i ? "," : "") + item;
  }
  text += "]}\n";
  fputs(text.c_str(), stdout);
  return 0;
}

// ---------------------------------------------------------------- the differential: a scripted duel must reproduce a natural one
// Duel A starts the production way from a seed and is played by a seeded random policy or by a network. Duel B is a Runner
// fed script lines: another seed, `order` = A's start, and before every `play` a `top` per seat with A's whole Deck, which
// moves nothing when the orders agree. Both live in one arena, so one snapshot before each step rolls both back for the
// causal checks on a divergence.
struct Bytes {
  std::vector<uint8_t> field[6];
};
Bytes obs_bytes(Duel &d) {
  Bytes b;
  if (d.env->done()) return b;
  d.observe();
  auto f = d.env->obs_fields();
  for (int i = 0; i < 6; ++i) b.field[i].assign(static_cast<const uint8_t *>(f.data[i]), static_cast<const uint8_t *>(f.data[i]) + f.size[i]);
  return b;
}
const char *kObsFields[6] = {"observation cards", "observation global", "observation decision", "observation selection", "observation actions", "observation history"};

// The first difference between two duels at a decision, or empty. Deck order is skipped for a seat whose top was refused.
// g_difference_text gets what differs in both duels for every kind of difference, and is empty when there is none.
std::string g_difference_text;  // the differing section in both duels, for the record
std::string hex_window(const std::vector<uint8_t> &v, size_t from, size_t n) {
  std::string out;
  char byte[3];
  for (size_t i = from; i < v.size() && i < from + n; ++i) {
    snprintf(byte, sizeof byte, "%02x", v[i]);
    out += byte;
  }
  return out;
}
std::string first_difference(Duel &a, Duel &b, const bool skip_order[2]) {
  g_difference_text.clear();
  auto sa = board_sections(a.env), sb = board_sections(b.env);
  if (sa.size() != sb.size()) {
    g_difference_text = "A: " + sa[0].second + " | B: " + sb[0].second;
    return "done";
  }
  for (size_t i = 0; i < sa.size(); ++i) {
    if (sa[i].first == "seat0 deck order" && skip_order[0]) continue;
    if (sa[i].first == "seat1 deck order" && skip_order[1]) continue;
    if (sa[i].second != sb[i].second) {
      g_difference_text = "A: " + sa[i].second.substr(0, 400) + " | B: " + sb[i].second.substr(0, 400);
      return sa[i].first;
    }
  }
  if (a.env->done() != b.env->done()) {
    g_difference_text = std::string("A: done ") + (a.env->done() ? "1" : "0") + " | B: done " + (b.env->done() ? "1" : "0");
    return "done";
  }
  if (a.env->done()) {
    if (a.env->reported_winner() == b.env->reported_winner() && a.env->reported_win_reason() == b.env->reported_win_reason()) return "";
    g_difference_text = "A: winner " + std::to_string(a.env->reported_winner()) + " reason " + std::to_string(a.env->reported_win_reason()) + " | B: winner " +
                        std::to_string(b.env->reported_winner()) + " reason " + std::to_string(b.env->reported_win_reason());
    return "winner";
  }
  Bytes x = obs_bytes(a), y = obs_bytes(b);
  for (int i = 0; i < 6; ++i)
    if (x.field[i] != y.field[i]) {
      size_t at = 0;
      while (at < x.field[i].size() && at < y.field[i].size() && x.field[i][at] == y.field[i][at]) ++at;
      size_t from = at - at % 16;
      g_difference_text = "first differing byte " + std::to_string(at) + " of " + std::to_string(x.field[i].size()) + "/" + std::to_string(y.field[i].size()) + ", bytes from " +
                          std::to_string(from) + " A: " + hex_window(x.field[i], from, 48) + " | B: " + hex_window(y.field[i], from, 48);
      return kObsFields[i];
    }
  return "";
}

// Did the cards present both before and after keep their relative order? A shuffle is the only thing that changes it.
bool relative_order_changed(const card_vector &before, const card_vector &after) {
  std::map<card *, size_t> at;
  for (size_t i = 0; i < after.size(); ++i) at[after[i]] = i;
  long last = -1;
  for (card *c : before) {
    auto it = at.find(c);
    if (it == at.end()) continue;
    if (static_cast<long>(it->second) < last) return true;
    last = static_cast<long>(it->second);
  }
  return false;
}

bool same_rng(Duel &a, Duel &b) { return std::memcmp(&a.env->core()->random, &b.env->core()->random, sizeof(::mt19937)) == 0; }

// Which physical copies sit where, by cardid: equal codes with other numbers mean another copy of the same card.
std::string numbering(FmEnv *e) {
  std::string out;
  walk_places(e->core()->game_field, [&](card *c) { out += std::to_string(c->cardid) + " "; });
  return out;
}

// The codes in every place, without object state.
std::string codes_in_places(FmEnv *e) {
  std::string out;
  walk_places(e->core()->game_field, [&](card *c) { out += std::to_string(c->data.code) + " "; });
  return out;
}

// Every place's card with a label, in walk_places' order: "seat0 deck 12" counts a Deck from its bottom.
std::vector<std::pair<std::string, card *>> labelled_places(FmEnv *e) {
  static const char *names[7] = {"deck", "hand", "monster zone", "spell/trap zone", "graveyard", "banished", "extra deck"};
  std::vector<std::pair<std::string, card *>> out;
  field *f = e->core()->game_field;
  for (int p = 0; p < 2; ++p) {
    auto &pl = f->player[p];
    const card_vector *lists[7] = {&pl.list_main, &pl.list_hand, &pl.list_mzone, &pl.list_szone, &pl.list_grave, &pl.list_remove, &pl.list_extra};
    for (int l = 0; l < 7; ++l)
      for (size_t i = 0; i < lists[l]->size(); ++i) {
        card *c = (*lists[l])[i];
        if (!c) continue;
        std::string label = "seat" + std::to_string(p) + " " + names[l] + " " + std::to_string(i);
        out.push_back({label, c});
        for (card *under : c->xyz_materials) out.push_back({label + " material", under});
      }
  }
  return out;
}

// The first place where two duels hold other physical copies, or empty.
std::string numbering_difference(FmEnv *a, FmEnv *b) {
  if (!a->started() || !b->started()) return "";
  auto pa = labelled_places(a), pb = labelled_places(b);
  for (size_t i = 0; i < pa.size() && i < pb.size(); ++i)
    if (pa[i].second->cardid != pb[i].second->cardid)
      return pa[i].first + ": code " + std::to_string(pa[i].second->data.code) + "/" + std::to_string(pb[i].second->data.code) + ", card id A " +
             std::to_string(pa[i].second->cardid) + " B " + std::to_string(pb[i].second->cardid);
  return pa.size() == pb.size() ? "" : "places differ in number";
}

// A Deck order section whose codes are the same, card by card, and whose positions differ only between face-down 0x8 and 0xA.
bool deck_marks_only(const std::string &x, const std::string &y) {
  std::istringstream in_x(x), in_y(y);
  std::string u, v;
  while (true) {
    bool more_x = static_cast<bool>(in_x >> u), more_y = static_cast<bool>(in_y >> v);
    if (more_x != more_y) return false;
    if (!more_x) return true;
    if (u == v) continue;
    size_t su = u.find('/'), sv = v.find('/');
    if (su == std::string::npos || sv == std::string::npos || u.substr(0, su) != v.substr(0, sv)) return false;
    std::string pu = u.substr(su + 1), pv = v.substr(sv + 1);
    if ((pu != "8" && pu != "10") || (pv != "8" && pv != "10")) return false;
  }
}

// Are two byte fields of rows of width w the same rows in another order?
bool same_rows(const std::vector<uint8_t> &x, const std::vector<uint8_t> &y, size_t w) {
  if (x.size() != y.size() || x.size() % w != 0) return false;
  std::vector<std::vector<uint8_t>> rx, ry;
  for (size_t i = 0; i < x.size(); i += w) rx.emplace_back(x.begin() + i, x.begin() + i + w), ry.emplace_back(y.begin() + i, y.begin() + i + w);
  std::sort(rx.begin(), rx.end());
  std::sort(ry.begin(), ry.end());
  return rx == ry;
}

// The pending decisions are the same up to order: the same decision row, and the option rows (12 bytes each) and selection rows
// (3 bytes each) of one duel the other's in another order. A copy elsewhere can reorder the options (they follow card ids) but
// cannot change which card an option names: a prompt about another card (another code to summon, to declare, to pick) is a
// difference that another copy's place does not explain by itself.
bool same_pending_decision(Duel &a, Duel &b) {
  if (a.env->done() || b.env->done()) return a.env->done() == b.env->done();
  Bytes x = obs_bytes(a), y = obs_bytes(b);
  return x.field[2] == y.field[2] && same_rows(x.field[3], y.field[3], 3) && same_rows(x.field[4], y.field[4], 12);
}

// Copy identity: the same codes in every place, the same life points, every zone, hand and pile the same as text, and the same
// pending decision up to the order of its options, the two duels differing only in which physical copy is where (card ids) or
// in the documented Deck mark: a face-down Deck card that has been in the hand keeps position 0xA, one that never left the Deck
// has 0x8, and a code-level `top` (or a resync that drew another copy) cannot tell them apart. Anything visible beyond that
// (another card in a hand, other life points, another position on the field, another phase, an option naming another card) is
// not this class.
bool copy_identity(Duel &da, Duel &db) {
  FmEnv *a = da.env, *b = db.env;
  if (!a->started() || !b->started()) return false;
  if (codes_in_places(a) != codes_in_places(b)) return false;
  auto sa = board_sections(a), sb = board_sections(b);
  if (sa.size() != sb.size()) return false;
  bool marks = false;
  for (size_t i = 0; i < sa.size(); ++i) {
    if (sa[i].second == sb[i].second) continue;
    const std::string &name = sa[i].first;
    bool deck_order = name.size() > 10 && name.compare(name.size() - 10, 10, "deck order") == 0;
    if (deck_order && deck_marks_only(sa[i].second, sb[i].second)) {
      marks = true;
      continue;
    }
    return false;
  }
  if (!same_pending_decision(da, db)) return false;
  return marks || numbering(a) != numbering(b);
}

struct GameOut {
  int compared = 0, events = 0;
  bool identical = false;  // no divergence of any kind, to the end
  std::string end, field, cls, detail;  // why the game stopped: done, cap, or a divergence that is not a random event
  int at = -1;
  std::string first_field, first_cls;  // the first divergence of any kind
  int first_at = -1;
  int copies_at = -1;  // the first compared decision at which the duels held other physical copies somewhere (invisible)
  int pick_at = -1, other_picks = 0;  // decisions where the option taken names another place in B than in A
  std::string pick_specs;
  std::string copies_where;
  std::map<std::string, long> refusals, by_class;
};

// The core's stream as bytes: its class has a const member, so it can be copied but not assigned.
using RngBytes = std::array<uint8_t, sizeof(::mt19937)>;
RngBytes rng_of(FmEnv *e) {
  RngBytes out;
  std::memcpy(out.data(), &e->core()->random, out.size());
  return out;
}

// Everything the causal checks need from just before a step: the arena holds both duels, the rest lives outside it.
struct BeforeStep {
  Snapshot arena;
  PublicMemory memory[2];
  std::set<card *> placed[2][2];  // [duel][seat]: Duel::placed
  bool encoded[2] = {false, false};
  bool unforced[2] = {false, false};      // per seat: its top was refused or disabled before this step
  bool order_differs[2] = {false, false};  // per seat: unforced, and B's Deck order (codes) was not A's before this step
  card_vector deck[2], hand[2];
  RngBytes rng{};
  std::mt19937 gen;
  int option = -1, step = -1;
};

// Both duels back to just before the step, B given A's random streams.
void roll_back(Duel &a, Duel &b, BeforeStep &before) {
  snapshot_restore(before.arena);
  a.memory = before.memory[0], b.memory = before.memory[1];
  a.encoded = before.encoded[0], b.encoded = before.encoded[1];
  for (int p = 0; p < 2; ++p) a.placed[p] = before.placed[0][p], b.placed[p] = before.placed[1][p];
  std::memcpy(&b.env->core()->random, &a.env->core()->random, sizeof(::mt19937));
  EnvPeek::gen(b.env) = EnvPeek::gen(a.env);
}

bool deck_codes_differ(FmEnv *a, FmEnv *b, int seat) {
  auto x = deck_top_first(a, seat), y = deck_top_first(b, seat);
  if (x.size() != y.size()) return true;
  for (size_t i = 0; i < x.size(); ++i)
    if (x[i]->data.code != y[i]->data.code) return true;
  return false;
}

// Why B left A at this step. B is rolled back to just before it and given A's random streams: if it then follows A, the
// step's randomness was the whole difference, and what A did in the step says which kind. Returns true in that case, with
// both duels left after the step and equal, as a transcript's `seed` line would leave them.
bool classify(Duel &a, Duel &b, BeforeStep &before, const std::string &variant, std::string *cls, std::string *detail) {
  roll_back(a, b, before);
  a.play(before.option);
  b.play(before.option);
  bool over = !a.env->started();
  bool core_used = !over && rng_of(a.env) != before.rng, env_used = before.gen != EnvPeek::gen(a.env);
  bool deck_shuffled = false, hand_shuffled = false;
  for (int p = 0; p < 2 && !over; ++p) {
    deck_shuffled |= relative_order_changed(before.deck[p], a.env->core()->game_field->player[p].list_main);
    hand_shuffled |= relative_order_changed(before.hand[p], a.env->core()->game_field->player[p].list_hand);
  }
  // A seat's Deck left unforced by a refused top may differ in order only; the rest must follow. Each seat on its own.
  bool skip[2] = {before.unforced[0], before.unforced[1]};
  std::string synced = first_difference(a, b, skip);
  bool random = synced.empty();
  if (random) {
    if (env_used && !core_used) *cls = "random: environment stream (End Phase hand-size discard)";
    else if (deck_shuffled) *cls = "random: Deck shuffle and Deck use inside one step";
    else if (hand_shuffled) *cls = "random: hand shuffle";
    else *cls = "random: coin, die or random pick";
  } else if (before.order_differs[0] || before.order_differs[1]) {
    // An unforced Deck whose order really was not A's going into the step: it can be the cause of anything after it.
    *cls = variant == "noop" ? "Deck order not forced (top disabled)" : "Deck order not forced (top refused)";
  } else if (!over && copy_identity(a, b)) {
    *cls = "copy identity: another copy of the same card in a place";
  } else {
    *cls = "unexplained";
  }
  *detail = "with A's random streams: " + (synced.empty() ? std::string("same") : synced) + (core_used ? "; core stream used" : "") + (env_used ? "; environment stream used" : "") +
            (deck_shuffled ? "; A's Deck shuffled" : "") + (hand_shuffled ? "; A's hand shuffled" : "");
  return random;
}

// After classify found no explanation: B rolled back once more and given A's random streams and A's numbering too (which
// physical copy is in each place: fm_deal.h apply_numbering, every card set re-sorted as a re-deal re-sorts them). The core
// reads a card id only to order card sets, so a random pick from a group, a group's first card, or a group's order follows
// the numbering. The pick can come steps before the difference shows (an operation takes a group's first card, and the
// card is moved only after a prompt), so it is tried from each of the last steps kept, nearest first: from there both duels
// replay the same options with the same streams. If B then follows A, the stop turned on which physical copy was where, with
// codes, zones and life points equal at every decision between. Returns 1 then (*back = how many steps back), 0 if no depth
// kept explains it (*back = the deepest tried), -1 if A's numbering could not be given to B. Leaves both duels after the
// replay; the caller stops the game there.
int numbering_explains(Duel &a, Duel &b, std::vector<BeforeStep> &ring, int k, int *back) {
  int result = -1;
  *back = 0;
  for (int j = 1; j <= static_cast<int>(ring.size()) && k - j >= 0; ++j) {
    BeforeStep &first = ring[(k - j) % ring.size()];
    if (first.step != k - j) break;
    *back = j;
    roll_back(a, b, first);
    SlotNumbering numbers;
    capture_numbering(a.env->core(), numbers);
    if (!apply_numbering(b.env->core(), numbers)) continue;
    rebuild_card_sets(b.env->core());
    result = 0;
    bool same = true;
    try {
      for (int t = k - j; t < k && same; ++t) {
        int option = ring[t % ring.size()].option;
        if (a.env->done() || b.env->done() || option >= b.count()) {
          same = false;
          break;
        }
        a.play(option);
        b.play(option);
      }
    } catch (const DuelVoid &) {
      same = false;
    }
    if (!same) continue;
    const BeforeStep &last = ring[(k - 1) % ring.size()];
    bool skip[2] = {last.unforced[0], last.unforced[1]};
    std::string saved = g_difference_text;
    same = first_difference(a, b, skip).empty();
    g_difference_text = saved;
    if (same) return 1;
  }
  return result;
}

// Every place's cards with their object state, for tracing one game (--trace-game).
std::string dump_places(FmEnv *e) {
  std::string out;
  if (!e->started()) return "over";
  for (const auto &kv : labelled_places(e)) {
    card *c = kv.second;
    char item[200];
    snprintf(item, sizeof item, "%s: code %u id %u field %u/%u pos %d prev %d\n", kv.first.c_str(), c->data.code, unsigned(c->cardid), unsigned(c->fieldid), unsigned(c->fieldid_r),
             int(c->current.position), int(c->previous.location));
    out += item;
  }
  return out;
}

int command_differential(std::map<std::string, std::string> &args) {
  int games = std::stoi(args.at("games")), worker = std::stoi(args.at("worker")), workers = std::stoi(args.at("workers"));
  uint64_t seed_base = std::stoull(args.at("seed-base"));
  int first_game = args.count("first-game") ? std::stoi(args["first-game"]) : 0;
  std::string variant = args.count("variant") ? args["variant"] : "codes", policy = args.count("policy") ? args["policy"] : "random";
  int cap = args.count("cap") ? std::stoi(args["cap"]) : 3000;
  // A random step's outcome is put in the script as a transcript would put it: a `seed N` line before the play, found by
  // trying this many N (as find-seed does). Without one the game goes on from A's streams and the script ends before it.
  int seed_tries = args.count("seed-tries") ? std::stoi(args["seed-tries"]) : 256;
  int trace_game = args.count("trace-game") ? std::stoi(args["trace-game"]) : -1;  // dump this game's stop to stderr
  bool legacy_reseed = args.count("legacy-reseed") != 0;  // with --seed-tries 0: the reseeds of the runs before December 8
  // codes: `top` as a script writes it. ids: test only, B's own physical cards put in A's places by cardid, through the same
  // refusals. noop: the negative control, no top at all. same-seed: B gets A's seed and no top, so B must be A exactly.
  if (variant != "codes" && variant != "ids" && variant != "noop" && variant != "same-seed") die("--variant is codes, ids, noop or same-seed");
  std::vector<std::string> names;
  for (const auto &kv : ygopro::main_decks_) names.push_back(kv.first);
  std::sort(names.begin(), names.end());
  const ednet::Net *net = nullptr;
  ednet::Scratch scratch;
  if (policy == "net") {
    if (g_nets.size() != 1) die("--policy net wants exactly one --net");
    net = g_nets.begin()->second.get();
    const char *err = nullptr;
    if (!ednet::create_scratch(scratch, net->config, &err)) die(err);
  } else if (policy != "random") {
    die("--policy is random or net");
  }
  FILE *out = fopen(args.at("out").c_str(), "w");
  if (!out) die("cannot write " + args.at("out"));
  std::string scripts = args.count("scripts") ? args["scripts"] : "";
  // The last steps' snapshots, for the causal checks: the last one for classify, the earlier ones for numbering_explains.
  static std::vector<BeforeStep> ring(args.count("numbering-depth") ? std::max(1, std::stoi(args["numbering-depth"])) : 8);
  for (int g = first_game; g < first_game + games; ++g) {
    if (g % workers != worker) continue;
    std::string deck0 = names[g % names.size()], deck1 = names[(g + 1 + (g / names.size()) % (names.size() - 1)) % names.size()];
    uint64_t seed_a = seed_base + g, seed_b = variant == "same-seed" ? seed_a : seed_a + 50000;
    if (seed_a < 98000000 || seed_b > 98099999) die("seeds must stay in 98000000-98099999");
    Duel a;
    start_production(a, deck0, deck1, seed_a);
    Runner b;
    b.share_arena = true;  // A is already in the arena: B's start must not clear it
    std::string script;
    auto feed = [&](const std::string &line) {
      script += line + "\n";
      b.exec(line);
    };
    feed("seed " + std::to_string(seed_b));
    feed("decks " + deck0 + " " + deck1);
    for (int p = 0; p < 2; ++p) {
      std::string line = "order " + std::to_string(p);
      for (uint32_t code : start_order(a.env, p)) line += " " + std::to_string(code);
      feed(line);
    }
    b.start(b.line_no);
    uint64_t pick = seed_a ^ 0x5eedULL;
    RepeatGuard guards[2];
    GameOut o;
    // The script as far as its own lines make B (every random step met by a `seed` line), and the position it ends in, for a
    // replay in a process of its own.
    size_t prefix_length = script.size(), play_at = 0, play_end = 0;  // where the last play line starts and ends in the script
    uint64_t prefix_hash = state_hash(b.duel.env), prefix_a_hash = state_hash(a.env);  // B is what the script makes; A what it should
    bool prefix_unforced = false;  // a seat's Deck order was unforced, so may differ from A's, at the prefix's end
    int seed_lines = 0, prefix_seed_lines = 0, seeds_not_found = 0, unseeded_at = -1;
    std::string unseeded_class;  // the random step no seed line was found for, where the script ends
    bool faithful = true;  // B is still what the script's lines make
    int retried_at = -1;
    auto mark_prefix = [&](const bool unforced[2]) {
      if (!faithful) return;
      prefix_length = script.size(), prefix_hash = state_hash(b.duel.env), prefix_a_hash = state_hash(a.env);
      prefix_unforced = unforced[0] || unforced[1], prefix_seed_lines = seed_lines;
    };
    // Before a decision, a `top` per seat that forces A's Deck order on B (codes), or B's own cards into A's places by card id
    // (ids). With record false the lines are run but not written: a trial, rolled back after.
    auto force_tops = [&](bool unforced[2], std::map<std::string, long> *refused_here, bool record) {
      if (a.env->done() || b.duel.env->done() || (variant != "codes" && variant != "ids")) return;
      for (int p = 0; p < 2; ++p) {
        auto wanted_a = deck_top_first(a.env, p);
        if (wanted_a.empty()) continue;  // nothing to order
        if (variant == "ids") {
          auto now = deck_top_first(b.duel.env, p);
          std::map<uint16_t, card *> by_id;
          for (card *c : now) by_id[c->cardid] = c;
          std::vector<card *> wanted, moved;
          for (card *c : wanted_a)
            if (by_id.count(c->cardid)) wanted.push_back(by_id[c->cardid]);
          std::string why = wanted.size() == now.size() ? reorder_refusal(b.duel, p, wanted, &moved) : "B's Deck holds other copies";
          if (why.empty()) apply_order(b.duel, p, wanted);
          else ++(*refused_here)[why], unforced[p] = true;
          continue;
        }
        std::string line = "top " + std::to_string(p);
        for (card *c : wanted_a) line += " " + std::to_string(c->data.code);
        try {
          if (record) feed(line);
          else b.exec(line);
        } catch (const Refused &refused) {
          ++(*refused_here)[refused.what()];
          unforced[p] = true;
          if (record) script.insert(script.size() - line.size() - 1, "# refused: ");
        }
      }
    };
    for (int k = 0;;) {
      bool unforced[2] = {variant == "noop", variant == "noop"};
      std::map<std::string, long> refused_here;
      force_tops(unforced, &refused_here, true);
      std::string diff = first_difference(a, b.duel, unforced);
      if (!diff.empty()) {
        BeforeStep &before = ring[(k > 0 ? k - 1 : 0) % ring.size()];  // just before the step that led here
        std::string cls = "start", detail;
        bool random = k > 0 && retried_at != k && classify(a, b.duel, before, variant, &cls, &detail);
        std::string stop_text = g_difference_text;
        if (k > 0 && retried_at == k) {
          // Equal just after the step, different after this decision's `top` lines: the lines themselves moved B away.
          bool live = a.env->started() && b.duel.env->started();
          bool order_differs = false;
          for (int p = 0; p < 2 && live; ++p) order_differs |= unforced[p] && deck_codes_differ(a.env, b.duel.env, p);
          if (order_differs) cls = variant == "noop" ? "Deck order not forced (top disabled)" : "Deck order not forced (top refused)";
          else if (live && copy_identity(a, b.duel)) cls = "copy identity: another copy of the same card in a place";
          else cls = "unexplained";
          detail = "equal after the step with A's random streams, different after this decision's top lines";
        } else if (!random && k > 0 && cls == "unexplained") {
          // The duels held the same codes everywhere going into the step. Does which physical copy is where explain it?
          if (g == trace_game) {
            fprintf(stderr, "TRACE game %d step %d option %d\n-- A after the step\n%s-- B after the step with A's streams\n%s", g, k, before.option, dump_places(a.env).c_str(),
                    dump_places(b.duel.env).c_str());
            roll_back(a, b.duel, before);
            Observation obs = a.observe();
            fprintf(stderr, "-- before the step: msg %s, options:\n", ygopro::msg_to_string(a.env->msg()).c_str());
            for (int i = 0; i < a.count(); ++i) fprintf(stderr, "  [%d] spec %s row %s\n", i, a.env->actions()[i].spec_.c_str(), hex_row(obs.actions + i * ednet::kActionCols, ednet::kActionCols).c_str());
            fprintf(stderr, "-- A before\n%s-- B before\n%s", dump_places(a.env).c_str(), dump_places(b.duel.env).c_str());
            for (int j = 6; j >= 1; --j) {
              if (k - j < 0 || ring[(k - j) % ring.size()].step != k - j) continue;
              BeforeStep &at = ring[(k - j) % ring.size()];
              roll_back(a, b.duel, at);
              Observation o2 = a.observe();
              field *f = a.env->core()->game_field;
              fprintf(stderr, "-- step %d: seat %d msg %s chain %d, option %d of %d: A spec '%s' B spec '%s' row %s\n", k - j, a.env->to_play(), ygopro::msg_to_string(a.env->msg()).c_str(),
                      int(f->core.current_chain.size()), at.option, a.count(), a.env->actions()[at.option].spec_.c_str(),
                      at.option < b.duel.count() ? b.duel.env->actions()[at.option].spec_.c_str() : "-", hex_row(o2.actions + at.option * ednet::kActionCols, ednet::kActionCols).c_str());
              for (const auto &ch : f->core.current_chain)
                fprintf(stderr, "     chain link: card %u (id %u) effect code %u\n", ch.triggering_effect->get_handler()->data.code, unsigned(ch.triggering_effect->get_handler()->cardid),
                        ch.triggering_effect->code);
            }
          }
          int back = 0;
          int numbered = numbering_explains(a, b.duel, ring, k, &back);
          if (numbered == 1) cls = "copy numbering: the step's result turned on which copy is where (B follows A given A's streams and card numbering)";
          detail += numbered == 1 ? "; given A's card numbering " + std::to_string(back) + " step(s) back, and A's streams: follows A"
                                  : numbered == 0 ? "; given A's card numbering up to " + std::to_string(back) + " step(s) back, and A's streams: still differs"
                                                  : "; A's card numbering could not be given to B";
        }
        if (o.first_at < 0) o.first_at = k, o.first_field = diff, o.first_cls = cls;
        if (random) {
          ++o.events, ++o.by_class[cls];
          // Both duels are just after the step and equal. Go on as a transcript would: a `seed N` line before the play that
          // makes the step come out as it did in A, found by trying N in turn as find-seed does.
          bool seeded = false;
          uint64_t n = 0;
          // A trial is judged as the decision after it will be: after that decision's top lines.
          for (int t = 0; variant == "codes" && faithful && t < seed_tries && !seeded; ++t) {
            n = seed_b * 1000003ULL + static_cast<uint64_t>(k) * 65536ULL + static_cast<uint64_t>(t);
            roll_back(a, b.duel, before);
            b.exec("seed " + std::to_string(n));
            a.play(before.option);
            b.duel.play(before.option);
            bool trial_unforced[2] = {false, false};
            std::map<std::string, long> ignored;
            force_tops(trial_unforced, &ignored, false);
            seeded = first_difference(a, b.duel, trial_unforced).empty();
          }
          if (seeded) {
            // The `seed` line goes before the play it seeds; the top lines fed after that play were undone and are fed again.
            script = script.substr(0, play_at) + "seed " + std::to_string(n) + "\n" + script.substr(play_at, play_end - play_at);
            ++seed_lines;
          } else {
            if (variant == "codes" && faithful) {
              ++seeds_not_found, unseeded_class = cls, unseeded_at = k;
              roll_back(a, b.duel, before);  // back to classify's outcome: B stepped with A's streams
              a.play(before.option);
              b.duel.play(before.option);
            }
            // No script line makes B this: the script ends before the step. Give B a stream of its own again, by a script line.
            faithful = false;
            script.resize(play_end);
            if (legacy_reseed) {
              // Before December 8 the differential reseeded B directly, not by a script line: kept to trace that run's stops.
              uint64_t x = seed_b * 1000003ULL + k;
              DealAccess::reseed(b.duel.env, static_cast<uint32_t>(splitmix(x)), static_cast<uint32_t>(splitmix(x)));
            } else if (!b.duel.env->done()) {
              feed("seed " + std::to_string(seed_b * 1000003ULL + k));
            }
          }
          retried_at = k;
          continue;
        }
        o.end = "diverged", o.field = diff, o.cls = cls, o.detail = detail + "; at the stop " + stop_text, o.at = k;
        ++o.by_class[cls];
        break;
      }
      for (const auto &kv : refused_here) o.refusals[kv.first] += kv.second;
      if (o.copies_at < 0 && a.env->started() && b.duel.env->started() && numbering(a.env) != numbering(b.duel.env))
        o.copies_at = k, o.copies_where = numbering_difference(a.env, b.duel.env);
      ++o.compared;
      if (a.env->done() || k >= cap) {
        mark_prefix(unforced);
        o.end = a.env->done() ? "done" : "cap";
        o.identical = o.first_at < 0;
        break;
      }
      // A's move. Both duels were just encoded by the comparison, so neither stamps.
      int count = a.count(), option = 0;
      Observation obs = a.observe();
      if (policy == "random") {
        option = static_cast<int>(splitmix(pick) % count);
      } else if (count > 1) {
        float value = 0;
        const float *logits = nullptr;
        if (ednet::evaluate_full(*net, scratch, pimc::to_raw(obs), true, &value, &logits) != ednet::kOk) die("network refused A's observation");
        std::string key = RepeatGuard::key_of(obs);
        int seat = a.env->to_play();
        option = best_allowed(logits, guards[seat].allowed(key, count));
        guards[seat].tried[key].insert(option);
      }
      std::string row = hex_row(obs.actions + option * ednet::kActionCols, ednet::kActionCols);
      b.duel.observe();
      // The option is the same row in both duels, but may name another place: the engine lists some options in object order,
      // so with other copies in places the same option can take another physical copy.
      if (option < b.duel.count()) {
        const std::string &sa = a.env->actions()[option].spec_, &sb = b.duel.env->actions()[option].spec_;
        if (sa != sb) {
          ++o.other_picks;
          if (o.pick_at < 0) o.pick_at = k, o.pick_specs = "msg " + ygopro::msg_to_string(a.env->msg()) + " option " + std::to_string(option) + ": A " + sa + " B " + sb;
          if (g == trace_game) fprintf(stderr, "TRACE pick at %d: %s\n", k, ("msg " + ygopro::msg_to_string(a.env->msg()) + " option " + std::to_string(option) + ": A " + sa + " B " + sb).c_str());
        }
      }
      mark_prefix(unforced);
      BeforeStep &next = ring[k % ring.size()];
      next.step = k;
      snapshot_take(next.arena);
      next.memory[0] = a.memory, next.memory[1] = b.duel.memory;
      next.encoded[0] = a.encoded, next.encoded[1] = b.duel.encoded;
      for (int p = 0; p < 2; ++p) {
        next.unforced[p] = unforced[p];
        next.order_differs[p] = unforced[p] && deck_codes_differ(a.env, b.duel.env, p);
        next.placed[0][p] = a.placed[p], next.placed[1][p] = b.duel.placed[p];
        next.deck[p] = a.env->core()->game_field->player[p].list_main;
        next.hand[p] = a.env->core()->game_field->player[p].list_hand;
      }
      next.rng = rng_of(a.env);
      next.gen = EnvPeek::gen(a.env);
      next.option = option;
      a.play(option);
      try {
        play_at = script.size();
        feed("play " + std::to_string(option) + " " + row);
        play_end = script.size();
      } catch (const Refused &refused) {
        o.end = "diverged", o.field = "play refused", o.cls = "unexplained", o.detail = refused.what(), o.at = k + 1;
        ++o.by_class[o.cls];
        break;
      }
      ++k;
    }
    auto map_json = [](const std::map<std::string, long> &m) {
      std::string text = "{";
      for (const auto &kv : m) text += (text.size() > 1 ? "," : "") + json_text(kv.first) + ":" + std::to_string(kv.second);
      return text + "}";
    };
    char hashes[1400];
    snprintf(hashes, sizeof hashes,
             "\"prefix_hash\":\"%016llx\",\"prefix_a_hash\":\"%016llx\",\"a_state_hash\":\"%016llx\",\"b_state_hash\":\"%016llx\",\"prefix_unforced\":%s,"
             "\"seed_lines\":%d,\"prefix_seed_lines\":%d,\"seeds_not_found\":%d,\"unseeded_at\":%d,\"unseeded_class\":%s,\"copies_at\":%d,\"copies_where\":%s,"
             "\"pick_at\":%d,\"other_picks\":%d,\"pick_specs\":%s",
             static_cast<unsigned long long>(prefix_hash), static_cast<unsigned long long>(prefix_a_hash),
             static_cast<unsigned long long>(state_hash(a.env)), static_cast<unsigned long long>(state_hash(b.duel.env)), prefix_unforced ? "true" : "false", seed_lines,
             prefix_seed_lines, seeds_not_found, unseeded_at, json_text(unseeded_class).c_str(), o.copies_at, json_text(o.copies_where).c_str(), o.pick_at, o.other_picks,
             json_text(o.pick_specs).c_str());
    fprintf(out,
            "{\"game\":%d,\"deck0\":%s,\"deck1\":%s,\"seed_a\":%llu,\"seed_b\":%llu,\"variant\":%s,\"policy\":%s,\"compared\":%d,\"identical\":%s,\"events\":%d,\"end\":%s,\"at\":%d,\"field\":%s,"
            "\"class\":%s,\"detail\":%s,\"first_at\":%d,\"first_field\":%s,\"first_class\":%s,\"by_class\":%s,\"refusals\":%s,%s}\n",
            g, json_text(deck0).c_str(), json_text(deck1).c_str(), static_cast<unsigned long long>(seed_a), static_cast<unsigned long long>(seed_b), json_text(variant).c_str(),
            json_text(policy).c_str(), o.compared, o.identical ? "true" : "false", o.events, json_text(o.end).c_str(), o.at, json_text(o.field).c_str(), json_text(o.cls).c_str(),
            json_text(o.detail).c_str(), o.first_at, json_text(o.first_field).c_str(), json_text(o.first_cls).c_str(), map_json(o.by_class).c_str(), map_json(o.refusals).c_str(), hashes);
    fflush(out);
    if (!scripts.empty() && variant == "codes") std::ofstream(scripts + "/game-" + std::to_string(g) + ".txt") << script.substr(0, prefix_length);
  }
  fclose(out);
  return 0;
}

// Unit checks on constructed duels, for what the differential cannot reach on its own: number parsing, the copy identity class
// against made differences (another copy, other life points, another card in a hand, a Deck mark), classify's Deck-order skip
// seat by seat, and the known-place Deck cards `top` must not move. Prints one JSON line; exits 1 on any failure.
int command_selftest(std::map<std::string, std::string> &args) {
  std::vector<std::string> failures;
  int checks = 0;
  auto check = [&](bool ok, const std::string &what) {
    ++checks;
    if (!ok) failures.push_back(what);
  };
  uint64_t v = 0;
  check(parse_number("4294967295", UINT32_MAX, &v) && v == UINT32_MAX, "2^32-1 is a code");
  check(!parse_number("4294967296", UINT32_MAX, &v), "2^32 is not a code");
  check(!parse_number("4369465711", UINT32_MAX, &v), "4369465711 is not a code");
  check(parse_number("18446744073709551615", UINT64_MAX, &v) && v == UINT64_MAX, "2^64-1 is a seed");
  check(!parse_number("18446744073709551616", UINT64_MAX, &v), "2^64 is not a seed");
  check(!parse_number("999999999999999999999999", UINT64_MAX, &v), "24 digits are not a seed");
  check(!parse_number("", UINT64_MAX, &v) && !parse_number("-1", UINT64_MAX, &v) && !parse_number("+1", UINT64_MAX, &v) && !parse_number("1x", UINT64_MAX, &v), "not numbers");
  check(parse_number("007", 10, &v) && v == 7 && !parse_number("11", 10, &v), "small bounds");
  bool threw = false;
  try {
    code_word("4369465711", 1);
  } catch (const Refused &) {
    threw = true;
  }
  check(threw, "code_word refuses 4369465711");

  std::string deck0 = args.count("deck0") ? args["deck0"] : "blackwing", deck1 = args.count("deck1") ? args["deck1"] : "frog_monarch";
  uint64_t seed = args.count("seed") ? std::stoull(args["seed"]) : 98097000;
  // A natural duel and a scripted twin of it in one arena: the same seed and start order, so the same duel.
  auto twin = [&](Duel &a, Runner &b) {
    start_production(a, deck0, deck1, seed);
    b.share_arena = true;
    b.exec("seed " + std::to_string(seed));
    b.exec("decks " + deck0 + " " + deck1);
    for (int p = 0; p < 2; ++p) {
      std::string line = "order " + std::to_string(p);
      for (uint32_t code : start_order(a.env, p)) line += " " + std::to_string(code);
      b.exec(line);
    }
    b.start(b.line_no);
  };
  bool none[2] = {false, false};
  // Two Deck indices (top first) of seat 0 holding the same code, or of different codes, from index `from` on.
  auto pair_of = [](FmEnv *e, int seat, bool same, size_t from, size_t *i, size_t *j) {
    auto d = deck_top_first(e, seat);
    for (*i = from; *i < d.size(); ++*i)
      for (*j = *i + 1; *j < d.size(); ++*j)
        if ((d[*i]->data.code == d[*j]->data.code) == same) return true;
    return false;
  };
  auto swapped = [](FmEnv *e, int seat, size_t i, size_t j) {
    auto d = deck_top_first(e, seat);
    std::swap(d[i], d[j]);
    return d;
  };
  {
    Duel a;
    Runner b;
    twin(a, b);
    check(first_difference(a, b.duel, none).empty(), "the twins are equal");
    check(!copy_identity(a, b.duel), "equal twins are not copy identity");
    check(same_pending_decision(a, b.duel), "equal twins have the same pending decision");
    check(same_rows({1, 2, 3, 4, 5, 6}, {4, 5, 6, 1, 2, 3}, 3), "option rows in another order are the same rows");
    check(!same_rows({1, 2, 3, 4, 5, 6}, {4, 5, 6, 1, 2, 7}, 3), "an option row naming another card is not the same rows");
    check(!same_rows({1, 2, 3, 4, 5, 6}, {1, 2, 4, 3, 5, 6}, 3), "bytes moved across rows are not the same rows");
    size_t i = 0, j = 0;
    check(pair_of(b.duel.env, 0, true, 0, &i, &j), "seat 0's Deck holds two copies of a card");
    auto original = deck_top_first(b.duel.env, 0);
    apply_order(b.duel, 0, swapped(b.duel.env, 0, i, j));
    check(first_difference(a, b.duel, none).empty(), "two copies swapped are no visible difference");
    check(copy_identity(a, b.duel), "two copies swapped are copy identity");
    auto &lp = b.duel.env->core()->game_field->player[0].lp;
    int32_t kept = lp;
    lp = kept - 400;
    check(first_difference(a, b.duel, none) == "seat0 life points", "other life points are a difference");
    check(!copy_identity(a, b.duel), "copies swapped and other life points are not copy identity");
    lp = kept;
    // Another card in a hand: the first hand card and a Deck card of another code trade places (lists only).
    auto &hand = b.duel.env->core()->game_field->player[0].list_hand;
    auto &main = b.duel.env->core()->game_field->player[0].list_main;
    size_t other = 0;
    while (other < main.size() && main[other]->data.code == hand[0]->data.code) ++other;
    std::swap(hand[0], main[other]);
    check(first_difference(a, b.duel, none) == "seat0 hand", "another card in a hand is a difference");
    check(!copy_identity(a, b.duel), "another card in a hand is not copy identity");
    std::swap(hand[0], main[other]);
    apply_order(b.duel, 0, original);
    check(first_difference(a, b.duel, none).empty() && !copy_identity(a, b.duel), "the twins are equal again");
    // The documented Deck mark: a face-down Deck card marked 0xA (it has been in the hand) against 0x8.
    card *marked = deck_top_first(b.duel.env, 0)[3];
    uint8 position = marked->current.position;
    marked->current.position = (position == 0x8) ? 0xA : 0x8;
    check(first_difference(a, b.duel, none) == "seat0 deck order", "a Deck mark is a difference");
    check(copy_identity(a, b.duel), "a Deck mark alone is copy identity");
    marked->current.position = POS_FACEUP_DEFENSE;
    check(!copy_identity(a, b.duel), "a face-up Deck card is not copy identity");
    marked->current.position = position;
    check(pair_of(b.duel.env, 0, false, 0, &i, &j), "seat 0's Deck holds two different cards");
    apply_order(b.duel, 0, swapped(b.duel.env, 0, i, j));
    check(!copy_identity(a, b.duel), "two different cards swapped are not copy identity");
    apply_order(b.duel, 0, original);
  }
  {
    // classify skips Deck order seat by seat: seat 0's top refused, seat 1's Deck made unlike A's at the bottom. The step must
    // not hide seat 1's difference, and the class must not be "not forced", since seat 0's order was A's.
    static BeforeStep before;
    for (int unforced_seat = 0; unforced_seat < 2; ++unforced_seat) {
      Duel a;
      Runner b;
      twin(a, b);
      int other_seat = 1 - unforced_seat;
      size_t i = 0, j = 0;
      size_t size = deck_top_first(b.duel.env, other_seat).size();
      check(pair_of(b.duel.env, other_seat, false, size - 6, &i, &j), "the other seat's Deck bottom holds two different cards");
      apply_order(b.duel, other_seat, swapped(b.duel.env, other_seat, i, j));
      a.observe();
      b.duel.observe();
      snapshot_take(before.arena);
      before.memory[0] = a.memory, before.memory[1] = b.duel.memory;
      before.encoded[0] = a.encoded, before.encoded[1] = b.duel.encoded;
      for (int p = 0; p < 2; ++p) {
        before.unforced[p] = p == unforced_seat;
        before.order_differs[p] = false;
        before.placed[0][p] = a.placed[p], before.placed[1][p] = b.duel.placed[p];
        before.deck[p] = a.env->core()->game_field->player[p].list_main;
        before.hand[p] = a.env->core()->game_field->player[p].list_hand;
      }
      before.rng = rng_of(a.env);
      before.gen = EnvPeek::gen(a.env);
      before.option = 0;
      a.play(0);
      b.duel.play(0);
      std::string cls, detail;
      bool random = classify(a, b.duel, before, "codes", &cls, &detail);
      std::string want = "seat" + std::to_string(other_seat) + " deck order";
      check(!random && detail.find(want) != std::string::npos && cls == "unexplained",
            "unforced seat " + std::to_string(unforced_seat) + ": classify hid or misclassed the other seat's Deck: " + cls + " / " + detail);
    }
  }
  {
    // Known-place Deck cards: `top` must not move one, and may reorder around it.
    Duel a;
    Runner b;
    twin(a, b);
    auto d = deck_top_first(b.duel.env, 0);
    size_t k = 0;
    while (k + 1 < d.size() && d[k]->data.code == d[k + 1]->data.code) ++k;
    std::string swap_line = "top 0 " + std::to_string(d[k + 1]->data.code) + " " + std::to_string(d[k]->data.code);
    for (size_t t = 0; t < k; ++t) swap_line.insert(6, std::to_string(d[k - 1 - t]->data.code) + " ");
    b.duel.placed[0] = {d[k + 3]};
    bool accepted = true;
    try {
      b.exec(swap_line);
    } catch (const Refused &) {
      accepted = false;
    }
    check(accepted && deck_top_first(b.duel.env, 0)[k] == d[k + 1], "a top that leaves the known card in place is accepted");
    // The card on top is known; naming a card below it of another code would move it down.
    auto now = deck_top_first(b.duel.env, 0);
    size_t below = 1;
    while (below < now.size() && now[below]->data.code == now[0]->data.code) ++below;
    b.duel.placed[0] = {now[0]};
    std::string refusal;
    try {
      b.exec("top 0 " + std::to_string(now[below]->data.code));
    } catch (const Refused &r) {
      refusal = r.what();
    }
    check(refusal.find("whose place is known") != std::string::npos, "a top that moves the known card is refused: " + refusal);
    // The bookkeeping: a card that arrives is known; a shuffle forgets every card.
    card_vector before[2] = {b.duel.env->core()->game_field->player[0].list_main, b.duel.env->core()->game_field->player[1].list_main};
    b.duel.placed[0].clear();
    card *arrived = before[0].back();
    before[0].pop_back();
    b.duel.note_placed(before);
    check(b.duel.placed[0] == std::set<card *>{arrived} && b.duel.placed[1].empty(), "a card that arrived on top is known");
    before[0] = b.duel.env->core()->game_field->player[0].list_main;
    std::reverse(before[0].begin(), before[0].end());
    b.duel.note_placed(before);
    check(b.duel.placed[0].empty(), "a shuffle forgets the known cards");
  }
  std::string text = "{\"selftest\":\"" + std::string(failures.empty() ? "pass" : "FAIL") + "\",\"checks\":" + std::to_string(checks) + ",\"failures\":[";
  for (size_t i = 0; i < failures.size(); ++i) text += (i ? "," : "") + json_text(failures[i]);
  printf("%s]}\n", text.c_str());
  return failures.empty() ? 0 : 1;
}

// A production duel's start order and a prefix of seeded random moves that ends before either Deck is first shuffled, at a
// decision with a choice: a position a script can reach with `order` alone. For the rank check against edison_search.
int command_natural(std::map<std::string, std::string> &args) {
  Duel a;
  uint64_t seed = std::stoull(args.at("seed"));
  start_production(a, args.at("deck0"), args.at("deck1"), seed);
  int limit = std::stoi(args.at("moves"));
  uint64_t pick = std::stoull(args.at("policy-seed"));
  std::vector<int> moves;
  int last_choice = -1;  // the longest prefix ending at a decision with a choice
  for (int k = 0; k < limit && !a.env->done(); ++k) {
    if (a.count() > 1) last_choice = k;
    card_vector before[2] = {a.env->core()->game_field->player[0].list_main, a.env->core()->game_field->player[1].list_main};
    int option = static_cast<int>(splitmix(pick) % a.count());
    a.play(option);
    moves.push_back(option);
    if (a.env->done()) break;
    if (relative_order_changed(before[0], a.env->core()->game_field->player[0].list_main) || relative_order_changed(before[1], a.env->core()->game_field->player[1].list_main)) break;
  }
  if (last_choice < 0) die("no decision with a choice before the first shuffle");
  moves.resize(last_choice);
  std::string text = "{\"moves\":[";
  for (size_t i = 0; i < moves.size(); ++i) text += (i ? "," : "") + std::to_string(moves[i]);
  text += "],\"order\":[";
  for (int p = 0; p < 2; ++p) {
    auto order = start_order(a.env, p);
    text += std::string(p ? "," : "") + "[";
    for (size_t i = 0; i < order.size(); ++i) text += (i ? "," : "") + std::to_string(order[i]);
    text += "]";
  }
  printf("%s]}\n", text.c_str());
  return 0;
}

// ---------------------------------------------------------------- serve: the script's ops one line at a time, with snapshots
// For a caller that must try options and back up many times (match_log.py). Each request is one line on stdin, each answer one
// JSON line on stdout:
//   decks / order / top / play / comment   as in a script        {"ok":true} or {"ok":false,"refused":why}
//   seed N                as in a script: {"ok":true,"seed":"start"} when it set the start seed (the duel has not started),
//                         {"ok":true,"seed":"reseed"} when it reseeded the running duel's streams
//   state                 the pending decision and the whole table, privileged throughout, the card named in each option
//                         included, which can be the opponent's face-down card (see state_json)
//   snapshot              {"ok":true,"handle":N}: the duel and the loader's own bookkeeping (public memory, baseline, repeat
//                         guards, the Deck cards whose place is known, decision and line counters, whether the decision is
//                         encoded)
//   restore N / drop N    back to snapshot N exactly / forget it
//   hash                  {"state_hash","table_hash"} as show prints them
//   quit
// The duel starts at the first `top` or `play` that is not refused, or at the first `state`, `hash` or `snapshot`, whichever
// comes first; from then on `seed` reseeds. A refused line changes nothing: not the line counter, and it does not start the
// duel (a `top` or `play` refused once the duel was started for it leaves it unstarted again). A malformed number (a card code
// above 2^32 - 1, an option index or handle too large, a seed of 2^64 or more) is refused like any other malformed line.
// A line the engine itself fails on answers {"ok":false,"error":why,"void":true}: the duel is then whatever the failure left.
// From then on every line but `restore`, `drop` and `quit` is refused ({"ok":false,"refused":..,"void":true}) until a restore.
// With --test-hooks, `test-void INDEX` plays option INDEX and then fails inside the engine's guard, for the tests of the above.
struct ServeSaved {
  Snapshot arena;
  PublicMemory memory;
  WorldBaseline baseline;
  std::set<card *> placed[2];
  bool encoded = false;
  RepeatGuard guards[2];
  long own_decisions[2] = {0, 0};
  int decision = 0, line_no = 0;
  ~ServeSaved() {
    __libc_free(arena.data);
    arena.data = nullptr;
  }
};

const char *place_name(int location) {
  switch (location) {
    case LOCATION_DECK: return "deck";
    case LOCATION_HAND: return "hand";
    case LOCATION_MZONE: return "mzone";
    case LOCATION_SZONE: return "szone";
    case LOCATION_GRAVE: return "grave";
    case LOCATION_REMOVED: return "removed";
    case LOCATION_EXTRA: return "extra";
  }
  return "other";
}

// Every card on the table: [cardid, code, controller, place, sequence, position, owner, attack, defense]. Attack and defense
// are -1 outside the Monster Zones. A Deck's sequence 0 is its bottom.
std::string cards_json(FmEnv *e) {
  field *f = e->core()->game_field;
  std::string out = "[";
  for (int p = 0; p < 2; ++p) {
    auto &pl = f->player[p];
    const std::pair<int, const card_vector *> places[] = {{LOCATION_DECK, &pl.list_main},  {LOCATION_HAND, &pl.list_hand},    {LOCATION_MZONE, &pl.list_mzone},
                                                          {LOCATION_SZONE, &pl.list_szone}, {LOCATION_GRAVE, &pl.list_grave}, {LOCATION_REMOVED, &pl.list_remove},
                                                          {LOCATION_EXTRA, &pl.list_extra}};
    for (const auto &place : places) {
      for (size_t i = 0; i < place.second->size(); ++i) {
        card *c = (*place.second)[i];
        if (!c) continue;
        int attack = -1, defense = -1;
        if (place.first == LOCATION_MZONE) guarded([&] {
            attack = c->get_attack();
            defense = c->get_defense();
          });
        char item[200];
        snprintf(item, sizeof item, "%s[%d,%u,%d,\"%s\",%d,%d,%d,%d,%d]", out.size() > 1 ? "," : "", int(c->cardid), c->data.code, p, place_name(place.first), int(i),
                 int(c->current.position), int(c->owner), attack, defense);
        out += item;
      }
    }
  }
  return out + "]";
}

std::string state_json(Runner &r) {
  FmEnv *e = r.duel.env;
  std::string out = "{\"ok\":true,\"decision\":" + std::to_string(r.decision) + ",\"line\":" + std::to_string(r.line_no);
  out += ",\"state_hash\":\"" + hex64(state_hash(e)) + "\",\"table_hash\":\"" + hex64(table_hash(e)) + "\"";
  if (e->done()) {
    char tail[160];
    snprintf(tail, sizeof tail, ",\"status\":\"OVER\",\"winner\":%d,\"reason\":%d,\"truncated\":%s}", e->reported_winner(), e->reported_win_reason(), e->truncated() ? "true" : "false");
    return out + tail;
  }
  Observation obs = r.duel.observe();
  field *f = e->core()->game_field;
  int seat = e->to_play();
  out += ",\"status\":\"OK\",\"seat\":" + std::to_string(seat) + ",\"msg\":" + json_text(ygopro::msg_to_string(e->msg())) + ",\"msg_id\":" + std::to_string(e->msg()) +
         ",\"turn\":" + std::to_string(f->infos.turn_id) + ",\"turn_player\":" + std::to_string(f->infos.turn_player) + ",\"phase\":" + json_text(phase_name(f->infos.phase)) +
         ",\"phase_id\":" + std::to_string(f->infos.phase) + ",\"lp\":[" + std::to_string(f->player[0].lp) + "," + std::to_string(f->player[1].lp) +
         "],\"chain\":" + std::to_string(f->core.current_chain.size()) + ",\"options\":[";
  const auto &actions = e->actions();
  for (size_t i = 0; i < actions.size(); ++i) {
    const auto &a = actions[i];
    long code = -1, id = -1;
    if (!a.spec_.empty()) {
      try {
        auto [controller, location, sequence, position] = ygopro::spec_to_ls(static_cast<uint8_t>(seat), a.spec_);
        (void)position;
        if (card *c = card_at(f, controller, location, sequence)) code = c->data.code, id = c->cardid;
      } catch (const std::exception &) {
      }
    }
    char item[400];
    snprintf(item, sizeof item,
             "%s{\"row\":\"%s\",\"spec\":%s,\"code\":%ld,\"card\":%ld,\"act\":%d,\"phase\":%d,\"finish\":%s,\"position\":%d,\"effect\":%d,\"number\":%d,\"place\":%d,"
             "\"attribute\":%d,\"cid\":%d}",
             i ? "," : "", i < static_cast<size_t>(obs.n_options) ? hex_row(obs.actions + i * ednet::kActionCols, ednet::kActionCols).c_str() : "", json_text(a.spec_).c_str(),
             code, id, int(a.act_), int(a.phase_), a.finish_ ? "true" : "false", int(a.position_), a.effect_, int(a.number_), int(a.place_), int(a.attribute_), int(a.cid_));
    out += item;
  }
  return out + "],\"cards\":" + cards_json(e) + "}";
}

int command_serve(std::map<std::string, std::string> &args) {
  Runner r;
  std::map<int, std::unique_ptr<ServeSaved>> saved;
  int next_handle = 1;
  bool voided = false, test_hooks = args.count("test-hooks") != 0;
  std::string line;
  auto answer = [](const std::string &text) {
    fputs((text + "\n").c_str(), stdout);
    fflush(stdout);
  };
  auto refuse = [&](const std::string &why) { answer("{\"ok\":false,\"refused\":" + json_text(why) + "}"); };
  while (std::getline(std::cin, line)) {
    auto w = words_of(line);
    const std::string op = w.empty() ? "" : w[0];
    if (voided && op != "quit" && op != "restore" && op != "drop") {
      answer("{\"ok\":false,\"refused\":" + json_text("the duel is void after an engine failure: restore a snapshot first") + ",\"void\":true}");
      continue;
    }
    bool was_started = r.started;
    int line_before = r.line_no;
    try {
      if (op == "quit") {
        answer("{\"ok\":true}");
        break;
      }
      if (op == "state" || op == "snapshot" || op == "hash") {
        if (w.size() != 1) {
          refuse(op + " takes nothing after it");
          continue;
        }
        r.start(r.line_no);
        if (op == "state") {
          answer(state_json(r));
        } else if (op == "hash") {
          answer("{\"ok\":true,\"state_hash\":\"" + hex64(state_hash(r.duel.env)) + "\",\"table_hash\":\"" + hex64(table_hash(r.duel.env)) + "\"}");
        } else {
          auto s = std::make_unique<ServeSaved>();
          s->memory = r.duel.memory, s->baseline = r.duel.baseline, s->encoded = r.duel.encoded;
          s->placed[0] = r.duel.placed[0], s->placed[1] = r.duel.placed[1];
          s->guards[0] = r.guards[0], s->guards[1] = r.guards[1];
          s->own_decisions[0] = r.own_decisions[0], s->own_decisions[1] = r.own_decisions[1];
          s->decision = r.decision, s->line_no = r.line_no;
          snapshot_take(s->arena);
          saved[next_handle] = std::move(s);
          answer("{\"ok\":true,\"handle\":" + std::to_string(next_handle++) + "}");
        }
        continue;
      }
      if (op == "restore" || op == "drop") {
        uint64_t handle = 0;
        bool parsed = w.size() == 2 && parse_number(w[1], INT32_MAX, &handle);
        auto it = parsed ? saved.find(static_cast<int>(handle)) : saved.end();
        if (it == saved.end()) {
          refuse("no snapshot " + (w.size() > 1 ? w[1] : std::string("")));
          continue;
        }
        if (op == "drop") {
          saved.erase(it);
        } else {
          // The bookkeeping first, the arena last: anything the old bookkeeping held in the arena is freed into memory that the
          // restore then overwrites.
          ServeSaved &s = *it->second;
          r.duel.memory = s.memory, r.duel.baseline = s.baseline, r.duel.encoded = s.encoded;
          r.duel.placed[0] = s.placed[0], r.duel.placed[1] = s.placed[1];
          r.guards[0] = s.guards[0], r.guards[1] = s.guards[1];
          r.own_decisions[0] = s.own_decisions[0], r.own_decisions[1] = s.own_decisions[1];
          r.decision = s.decision, r.line_no = s.line_no;
          snapshot_restore(s.arena);
          voided = false;
        }
        answer("{\"ok\":true}");
        continue;
      }
      if (op == "test-void" && test_hooks) {
        // A play that the engine fails on after stepping: the duel is left half-stepped, as a real failure leaves it.
        uint64_t index = 0;
        if (w.size() != 2 || !parse_number(w[1], INT32_MAX, &index)) {
          refuse("test-void wants an option index");
          continue;
        }
        r.start(r.line_no);
        if (r.duel.env->done() || static_cast<int>(index) >= r.duel.count()) {
          refuse("test-void: no such option");
          continue;
        }
        ++r.line_no;
        FmEnv *e = r.duel.env;
        r.duel.call([&] {
          if (!r.duel.encoded) e->stamp();
          e->step(static_cast<int>(index));
          throw std::runtime_error("planted failure after the step (test hook)");
        });
      }
      try {
        r.exec(line);
      } catch (const Refused &refused) {
        r.line_no = line_before;
        if (!was_started && r.started) r.started = false;  // the line started the duel only to be refused: unstart it
        refuse(refused.what());
        continue;
      }
      if (op == "seed") answer("{\"ok\":true,\"seed\":\"" + r.seed_kind + "\"}");
      else answer("{\"ok\":true}");
    } catch (const Refused &refused) {
      r.line_no = line_before;
      if (!was_started && r.started) r.started = false;
      refuse(refused.what());
    } catch (const std::exception &ex) {
      // An engine failure (or anything unforeseen) inside a line: the duel cannot be trusted until a restore.
      if (r.started) voided = true;
      answer("{\"ok\":false,\"error\":" + json_text(ex.what()) + ",\"void\":true}");
    }
  }
  return 0;
}

// ---------------------------------------------------------------- rows: the acting seat's observation at chosen points
// For tools/edison/players/player_rows.py, which writes training rows from the players' games. The script is run once, line
// by line, as show runs it. Before line N+1 runs (after the script's first N lines, comments and blank lines counted), for
// each N in --cuts, one JSON line:
//   {"cut":N,"state":<serve's state at that point>,"obs":{"cards","global","decision","selection","actions","history"}}
// "obs" is the acting seat's observation exactly as fill_observation hands it to the network (rank's to_raw reads the same
// six fields): each byte field as hex, "decision" as its twelve int32 values, "actions" for the offered options only. It is
// the production observation, oppo_info off: the opponent's hand, face-down cards and both Decks' unseen cards are not in it.
// "state" is privileged (its options name any card) and is for checks only: the table hash and the option rows say the
// script stands at the decision, and the options' places let the caller merge copies as review.py does. Nothing of it may
// reach a row.
// A cut at the end of the script is the state the whole script leaves. A cut before the duel has started starts it there, as
// run_script ends rank's script; it is refused when a line after it would then change meaning (a `seed` before the start
// sets the start seed, after it reseeds) or would be refused (`decks`, `order`, `discard_choice`). Nothing in this command
// changes what any other command does.
//   edison_position rows --root R --registry F --script S --cuts N1,N2,... [--code-list v2 --id-row-sha X]
int command_rows(std::map<std::string, std::string> &args) {
  std::set<size_t> cuts;
  {
    std::string text = args.count("cuts") ? args["cuts"] : "";
    std::stringstream in(text);
    std::string item;
    while (std::getline(in, item, ',')) {
      uint64_t n = 0;
      if (!parse_number(item, UINT32_MAX, &n)) die("--cuts wants line counts separated by commas, not '" + item + "'");
      cuts.insert(static_cast<size_t>(n));
    }
    if (cuts.empty()) die("rows wants --cuts");
  }
  const std::string path = args.at("script");
  auto lines = read_script(path);
  if (*cuts.rbegin() > lines.size()) die("a cut past the script's end: " + std::to_string(*cuts.rbegin()) + " of " + std::to_string(lines.size()) + " lines");
  Runner r;
  auto emit = [&](size_t n) {
    if (!r.started) {
      for (size_t m = n; m < lines.size(); ++m) {
        auto w = words_of(lines[m]);
        if (w.empty()) continue;
        if (w[0] == "play" || w[0] == "top") break;
        if (w[0] == "seed" || w[0] == "decks" || w[0] == "order" || w[0] == "discard_choice")
          throw Refused(static_cast<int>(m + 1), "a cut before the duel starts would change this line's meaning; cut after it");
      }
      r.start(r.line_no);
    }
    std::string text = "{\"cut\":" + std::to_string(n) + ",\"state\":" + state_json(r);
    if (!r.duel.env->done()) {
      Observation obs = r.duel.observe();
      auto f = r.duel.env->obs_fields();
      auto bytes = [&](int i) { return "\"" + hex_row(static_cast<const uint8_t *>(f.data[i]), static_cast<int>(f.size[i])) + "\""; };
      if (f.size[2] != ednet::kDecisionCols * sizeof(int32_t)) die("the decision field is not twelve int32 values");
      std::string decision = "[";
      for (int i = 0; i < ednet::kDecisionCols; ++i) decision += (i ? "," : "") + std::to_string(obs.decision[i]);
      // The production info fields obs.audit checks, as WriteState left them for this observation.
      auto info = [](auto &&a) { return std::to_string(*static_cast<const int *>(a.Data())); };
      auto &st = *FmEnv::g_obs;
      text += ",\"info\":{\"num_options\":" + info(st["info:num_options"_]) + ",\"legal_options\":" + info(st["info:legal_options"_]) +
              ",\"action_overflow\":" + info(st["info:action_overflow"_]) + "}";
      text += ",\"obs\":{\"n_options\":" + std::to_string(obs.n_options) + ",\"cards\":" + bytes(0) + ",\"global\":" + bytes(1) + ",\"decision\":" + decision +
              "],\"selection\":" + bytes(3) + ",\"actions\":\"" + hex_row(obs.actions, obs.n_options * ednet::kActionCols) + "\",\"history\":" + bytes(5) + "}";
    }
    text += "}\n";
    fputs(text.c_str(), stdout);
  };
  try {
    for (size_t n = 0; n <= lines.size(); ++n) {
      if (cuts.count(n)) emit(n);
      if (n == lines.size()) break;
      r.exec(lines[n]);
    }
  } catch (const Refused &refused) {
    fflush(stdout);
    fprintf(stderr, "edison_position: %s line %d: REFUSED: %s\n", path.c_str(), refused.line, refused.what());
    exit(3);
  }
  fflush(stdout);
  return 0;
}

}  // namespace

int main(int argc, char **argv) {
  if (argc < 2) die("usage: edison_position show|rank|serve|differential|natural --option value ...");
  std::string command = argv[1];
  std::map<std::string, std::string> args;
  std::vector<std::string> nets;
  for (int i = 2; i < argc; ++i) {
    std::string key = argv[i];
    if (key.rfind("--", 0) != 0) die("bad argument " + key);
    bool flag = i + 1 >= argc || std::string(argv[i + 1]).rfind("--", 0) == 0;
    std::string value = flag ? "1" : argv[++i];
    if (key == "--net") nets.push_back(value);
    else args[key.substr(2)] = value;
  }
  try {
    const CodeList list = code_list_of(args.count("code-list") ? args["code-list"] : "v1");
    if (list.unknown_row != static_cast<int>(args.count("id-row-sha"))) die("--id-row-sha goes with --code-list v2 and only with it");
    ForwardModelConfig config;
    config.root = args.at("root");
    config.registry = args.at("registry");
    config.codes = list.file;
    init_forward_model(config);
    load_registry(args.at("registry"));
    for (const auto &spec : nets) load_net(spec, args.at("codes-sha"), list, list.unknown_row ? args["id-row-sha"] : "");
    if (command == "show") return command_show(args);
    if (command == "rank") return command_rank(args);
    if (command == "differential") return command_differential(args);
    if (command == "natural") return command_natural(args);
    if (command == "selftest") return command_selftest(args);
    if (command == "serve") return command_serve(args);
    if (command == "rows") return command_rows(args);
  } catch (const std::exception &ex) {
    die(ex.what());
  }
  die("unknown command " + command);
}
