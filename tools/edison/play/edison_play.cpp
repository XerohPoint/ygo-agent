// edison_play: a live duel for a person against the networks, on the position loader's own true duel.
//
//   edison_play --root R --registry F --net NAME=PATH=PARAMS_SHA ... --codes-sha C --code-list v2 --id-row-sha X
//
// One op a line on stdin, one JSON answer a line on stdout:
//   decks NAME0 NAME1, order SEAT CODE..., seed N, discard_choice SEAT..., play INDEX [HEXROW]
//                                                                          the loader's script ops, unchanged (Runner::exec)
//   view SEAT        the table as SEAT may know it, and the options when SEAT is to act
//   rank NAME        net NAME's logits over the acting seat's options, from that seat's own observation
//   search NAME BUDGET DEPTH MAX_CANDIDATES SEED    the search from the acting seat's view, as `edison_position rank`
//   quit
//
// This file adds no rule and no engine state. It includes edison_position.cpp whole (its main renamed), so the duel is
// built and stepped by the same code the loader's acceptance test covers, and a game played here is a loader script.
//
// Hidden information. `view SEAT` is the only op whose answer may be shown to a person, and it names a card only when
// seen_by() says SEAT may know it:
//   - SEAT's own cards in its hand, on its field, banished and in its Extra Deck;
//   - any card in a Graveyard; a face-up banished card; a face-up card on the field or in an Extra Deck;
//   - an opponent's card in the hand or face-down on the field that the true duel's PublicMemory tracks for SEAT
//     (fm_deal.h: shown to SEAT by a reveal, or seen going there, and not since mixed with unseen cards). That memory is
//     what the search's deal pins for the same seat, so the person and the search are held to one rule;
//   - a card of SEAT's own Deck only as an option the pending decision offers (a search shows them). The option's spec
//     carries the card's place in the Deck, which the seat may not know: the driver must not pass specs on (play.py).
// The kind of the pending prompt (`msg`) and the options are given only when SEAT is the seat to act.
// Everything else is a place and a position with no code and no card id. Deck order is never given to anyone.
// `rank` and `search` evaluate the acting seat's own observation, as the loader's rank does; nothing there reads hidden
// state. Their answers carry the acting seat's option rows and are for the program that records the game, not for a
// person on the other seat.
#define main edison_position_main
#include "../position/edison_position.cpp"
#undef main

namespace {

bool seen_by(Duel &d, int viewer, card *c) {
  if (!c) return false;
  int location = c->current.location, controller = c->current.controler;
  bool face_up = (c->current.position & POS_FACEUP) != 0;
  uint8_t tracked = c->cardid < d.memory.cls[viewer].size() ? d.memory.cls[viewer][c->cardid] : uint8_t(kUntracked);
  switch (location) {
    case LOCATION_GRAVE: return true;
    case LOCATION_REMOVED: return face_up || controller == viewer;
    case LOCATION_MZONE:
    case LOCATION_SZONE: return controller == viewer || face_up || tracked == kSetOnField;
    case LOCATION_HAND: return controller == viewer || tracked == kInHand;
    case LOCATION_EXTRA: return controller == viewer || face_up;
  }
  return false;  // a Deck, an overlay, anywhere else
}

// One card in a place: its sequence and position always; its code, id and stats only when the viewer may know it.
std::string seen_card_json(Duel &d, int viewer, card *c, int sequence) {
  char item[240];
  if (!seen_by(d, viewer, c)) {
    snprintf(item, sizeof item, "{\"seq\":%d,\"pos\":%d,\"code\":null}", sequence, int(c->current.position));
    return item;
  }
  int attack = -1, defense = -1;
  if (c->current.location == LOCATION_MZONE && (c->current.position & POS_FACEUP)) guarded([&] {
      attack = c->get_attack();
      defense = c->get_defense();
    });
  bool by_memory = c->current.controler != viewer && !(c->current.position & POS_FACEUP) &&
                   (c->current.location == LOCATION_MZONE || c->current.location == LOCATION_SZONE || c->current.location == LOCATION_HAND);
  snprintf(item, sizeof item, "{\"seq\":%d,\"pos\":%d,\"code\":%u,\"id\":%d,\"atk\":%d,\"def\":%d,\"remembered\":%s}", sequence, int(c->current.position), c->data.code,
           int(c->cardid), attack, defense, by_memory ? "true" : "false");
  return item;
}

std::string place_json(Duel &d, int viewer, card *c) {
  if (!c) return "null";
  char item[200];
  snprintf(item, sizeof item, "{\"controller\":%d,\"place\":\"%s\",\"card\":", int(c->current.controler), place_name(c->current.location));
  return std::string(item) + seen_card_json(d, viewer, c, int(c->current.sequence)) + "}";
}

std::string view_json(Runner &r, int viewer) {
  Duel &d = r.duel;
  FmEnv *e = d.env;
  std::string out = "{\"ok\":true,\"viewer\":" + std::to_string(viewer) + ",\"decision\":" + std::to_string(r.decision) + ",\"decks\":[" + json_text(r.deck[0]) + "," +
                    json_text(r.deck[1]) + "]";
  if (e->done()) {
    char tail[160];
    snprintf(tail, sizeof tail, ",\"status\":\"OVER\",\"winner\":%d,\"reason\":%d,\"truncated\":%s}", e->reported_winner(), e->reported_win_reason(), e->truncated() ? "true" : "false");
    return out + tail;
  }
  field *f = e->core()->game_field;
  int seat = e->to_play();
  // Which prompt is pending is told only to the seat it is put to: that the other seat is asked to respond at all says it
  // holds something to respond with. `seat` is for the program driving the game, which must not pass it on (board.py).
  out += ",\"status\":\"OK\",\"seat\":" + std::to_string(seat) + (seat == viewer ? ",\"msg\":" + json_text(ygopro::msg_to_string(e->msg())) : std::string("")) + ",\"turn\":" +
         std::to_string(f->infos.turn_id) +
         ",\"turn_player\":" + std::to_string(f->infos.turn_player) + ",\"phase\":" + json_text(phase_name(f->infos.phase)) + ",\"phase_id\":" + std::to_string(f->infos.phase) +
         ",\"lp\":[" + std::to_string(f->player[0].lp) + "," + std::to_string(f->player[1].lp) + "]";
  // The chain: an activated card or effect is announced to both players, and so are its targets as places.
  out += ",\"chain\":[";
  bool first = true;
  for (const auto &link : f->core.current_chain) {
    card *handler = link.triggering_effect ? link.triggering_effect->get_handler() : nullptr;
    if (!first) out += ",";
    first = false;
    out += "{\"player\":" + std::to_string(int(link.triggering_player)) + ",\"code\":" + (handler ? std::to_string(handler->data.code) : std::string("null")) + ",\"from\":\"" +
           place_name(link.triggering_location) + "\",\"targets\":[";
    bool first_target = true;
    if (link.target_cards)
      for (card *t : link.target_cards->container) {
        if (!first_target) out += ",";
        first_target = false;
        out += place_json(d, viewer, t);
      }
    out += "]}";
  }
  out += "]";
  // The attack in progress, during the Battle Step and the Damage Step only.
  int phase = f->infos.phase;
  // (Whether the pending prompt is the battle command is public: it is the turn player choosing its next attack.)
  bool in_attack = (phase == PHASE_BATTLE_STEP || phase == PHASE_DAMAGE || phase == PHASE_DAMAGE_CAL) && f->core.attacker &&
                   f->core.attacker->current.location == LOCATION_MZONE && e->msg() != MSG_SELECT_BATTLECMD;
  out += ",\"attack\":";
  if (in_attack) {
    card *target = f->core.attack_target;
    if (target && target->current.location != LOCATION_MZONE) target = nullptr;
    out += "{\"attacker\":" + place_json(d, viewer, f->core.attacker) + ",\"target\":" + place_json(d, viewer, target) + "}";
  } else {
    out += "null";
  }
  out += ",\"seats\":[";
  for (int p = 0; p < 2; ++p) {
    auto &pl = f->player[p];
    out += p ? ",{" : "{";
    auto list = [&](const char *name, const card_vector &cards) {
      out += std::string("\"") + name + "\":[";
      bool any = false;
      for (size_t i = 0; i < cards.size(); ++i) {
        if (!cards[i]) continue;
        if (any) out += ",";
        any = true;
        out += seen_card_json(d, viewer, cards[i], static_cast<int>(i));
      }
      out += "],";
    };
    if (p == viewer) {
      list("hand", pl.list_hand);
    } else {
      // The opponent's hand: a count, and the cards in it the viewer knows, in no order.
      std::vector<uint32_t> known;
      for (card *c : pl.list_hand)
        if (seen_by(d, viewer, c)) known.push_back(c->data.code);
      std::sort(known.begin(), known.end());
      out += "\"hand_count\":" + std::to_string(pl.list_hand.size()) + ",\"hand_known\":[";
      for (size_t i = 0; i < known.size(); ++i) out += (i ? "," : "") + std::to_string(known[i]);
      out += "],";
    }
    list("monsters", pl.list_mzone);
    list("spells", pl.list_szone);
    list("grave", pl.list_grave);
    list("removed", pl.list_remove);
    if (p == viewer) list("extra", pl.list_extra);
    out += "\"extra_count\":" + std::to_string(pl.list_extra.size()) + ",\"deck_count\":" + std::to_string(pl.list_main.size()) + "}";
  }
  out += "]";
  if (seat == viewer) {
    Observation obs = d.observe();
    const auto &actions = e->actions();
    out += ",\"options\":[";
    for (size_t i = 0; i < actions.size(); ++i) {
      const auto &a = actions[i];
      std::string shown = "null";
      if (!a.spec_.empty()) {
        try {
          auto [controller, location, sequence, position] = ygopro::spec_to_ls(static_cast<uint8_t>(seat), a.spec_);
          (void)position;
          card *c = card_at(f, controller, location, sequence);
          // An offered card of the viewer's own Deck is shown to it by the prompt itself.
          if (c && (seen_by(d, viewer, c) || (location == LOCATION_DECK && controller == viewer))) shown = std::to_string(c->data.code);
        } catch (const std::exception &) {
        }
      }
      char item[400];
      snprintf(item, sizeof item, "%s{\"row\":\"%s\",\"spec\":%s,\"code\":%s,\"act\":%d,\"phase\":%d,\"finish\":%s,\"position\":%d,\"effect\":%d,\"number\":%d,\"place\":%d,\"attribute\":%d}",
               i ? "," : "", i < static_cast<size_t>(obs.n_options) ? hex_row(obs.actions + i * ednet::kActionCols, ednet::kActionCols).c_str() : "", json_text(a.spec_).c_str(),
               shown.c_str(), int(a.act_), int(a.phase_), a.finish_ ? "true" : "false", int(a.position_), a.effect_, int(a.number_), int(a.place_), int(a.attribute_));
      out += item;
    }
    out += "]";
  }
  return out + "}";
}

std::map<std::string, ednet::Scratch> g_scratch;

ednet::Scratch &scratch_of(const std::string &name) {
  auto it = g_scratch.find(name);
  if (it != g_scratch.end()) return it->second;
  const char *err = nullptr;
  if (!ednet::create_scratch(g_scratch[name], g_nets.at(name)->config, &err)) throw std::runtime_error(err);
  return g_scratch[name];
}

// The acting seat's own observation through one network, and optionally the search from that seat's view. As command_rank.
std::string rank_json(Runner &r, const std::string &name, bool with_search, const pimc::Config &config) {
  Duel &duel = r.duel;
  if (duel.env->done()) return "{\"ok\":true,\"status\":\"OVER\"}";
  const ednet::Net &net = *g_nets.at(name);
  ednet::Scratch &scratch = scratch_of(name);
  int seat = duel.env->to_play(), count = duel.count();
  Observation obs = duel.observe();
  ednet::RawObs raw = pimc::to_raw(obs);
  float value = 0;
  const float *logits = nullptr;
  int verdict = ednet::evaluate_full(net, scratch, raw, true, &value, &logits);
  if (verdict != ednet::kOk) throw std::runtime_error("network refused the observation: status " + std::to_string(verdict));
  std::vector<float> root(logits, logits + count);
  std::vector<int> allowed = r.guards[seat].allowed(RepeatGuard::key_of(obs), count);
  char number[200];
  snprintf(number, sizeof number, "{\"ok\":true,\"status\":\"OK\",\"seat\":%d,\"decision\":%d,\"value\":%.9g,\"logits\":[", seat, r.decision, value);
  std::string out = number;
  for (int i = 0; i < count; ++i) {
    snprintf(number, sizeof number, "%s%.9g", i ? "," : "", root[i]);
    out += number;
  }
  out += "],\"allowed\":[";
  for (size_t i = 0; i < allowed.size(); ++i) out += (i ? "," : "") + std::to_string(allowed[i]);
  out += "],\"rows\":[";
  for (int i = 0; i < count; ++i) out += std::string(i ? "," : "") + "\"" + hex_row(obs.actions + i * ednet::kActionCols, ednet::kActionCols) + "\"";
  out += "]";
  if (with_search) {
    DealAssumption assumption;
    assumption.opponent_main = main_deck_of(r.deck[1 - seat]);
    std::shared_ptr<void> holder;
    auto world = TestAccess::open_on(duel.env, duel.memory, duel.baseline, seat, holder);
    pimc::Result result = pimc::search(*world, net, scratch, root.data(), allowed, assumption, config, static_cast<uint64_t>(r.own_decisions[seat]));
    world.reset();
    const auto &c = result.counters;
    snprintf(number, sizeof number, ",\"chosen\":%d,\"greedy\":%d,\"rollouts\":%ld,\"deals_ok\":%ld,\"deals_refused\":%ld,\"worlds_void\":%ld,\"means\":[", result.chosen, result.greedy,
             c.rollouts, c.deals_ok, c.deals_refused, c.worlds_void);
    out += number;
    for (int i = 0; i < count; ++i) {
      if (result.options[i].deals) snprintf(number, sizeof number, "%s%.9g", i ? "," : "", result.options[i].mean);
      else snprintf(number, sizeof number, "%snull", i ? "," : "");
      out += number;
    }
    out += "]";
  }
  return out + "}";
}

int command_play() {
  Runner r;
  bool voided = false;
  std::string line;
  auto answer = [](const std::string &text) {
    fputs((text + "\n").c_str(), stdout);
    fflush(stdout);
  };
  auto refuse = [&](const std::string &why) { answer("{\"ok\":false,\"refused\":" + json_text(why) + "}"); };
  while (std::getline(std::cin, line)) {
    auto w = words_of(line);
    const std::string op = w.empty() ? "" : w[0];
    if (op == "quit") {
      answer("{\"ok\":true}");
      break;
    }
    if (voided) {
      answer("{\"ok\":false,\"refused\":\"the duel is void after an engine failure\",\"void\":true}");
      continue;
    }
    bool was_started = r.started;
    int line_before = r.line_no;
    try {
      if (op == "view") {
        uint64_t seat = 0;
        if (w.size() != 2 || !parse_number(w[1], 1, &seat)) {
          refuse("view wants a seat, 0 or 1");
          continue;
        }
        r.start(r.line_no);
        answer(view_json(r, static_cast<int>(seat)));
        continue;
      }
      if (op == "rank" || op == "search") {
        bool search = op == "search";
        if (w.size() != (search ? 6u : 2u) || !g_nets.count(w[1])) {
          refuse(search ? "search wants a loaded net's name, a budget, a depth, the most candidates and a seed" : "rank wants a loaded net's name");
          continue;
        }
        pimc::Config config;
        if (search) {
          uint64_t budget = 0, depth = 0, most = 0, seed = 0;
          if (!parse_number(w[2], 1 << 20, &budget) || !parse_number(w[3], 4096, &depth) || !parse_number(w[4], 4096, &most) || !parse_number(w[5], UINT64_MAX, &seed) || !budget || !depth) {
            refuse("search: a number is out of range");
            continue;
          }
          config.budget = static_cast<int>(budget), config.depth = static_cast<int>(depth), config.max_candidates = static_cast<int>(most);
          config.margin_z = 1.0, config.halving = false, config.seed = seed, config.keep_samples = false;
        }
        r.start(r.line_no);
        answer(rank_json(r, w[1], search, config));
        continue;
      }
      if (op != "decks" && op != "order" && op != "seed" && op != "play" && op != "discard_choice") {
        refuse("unknown operation " + op);
        continue;
      }
      r.exec(line);
      answer("{\"ok\":true}");
    } catch (const Refused &refused) {
      r.line_no = line_before;
      if (!was_started && r.started) r.started = false;
      refuse(refused.what());
    } catch (const std::exception &ex) {
      // An engine failure inside a line: the duel cannot be trusted any more. The game ends here and is recorded as void.
      if (r.started) voided = true;
      answer("{\"ok\":false,\"error\":" + json_text(ex.what()) + ",\"void\":true}");
    }
  }
  return 0;
}

}  // namespace

// The loader's own start-up (edison_position.cpp, main), for one command. Keep the two in step.
int main(int argc, char **argv) {
  // With a command word this is the loader itself, built from the same source: `EDISON_POSITION_BIN` may name this binary.
  if (argc > 1 && std::string(argv[1]).rfind("--", 0) != 0) return edison_position_main(argc, argv);
  std::map<std::string, std::string> args;
  std::vector<std::string> nets;
  for (int i = 1; i < argc; ++i) {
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
    return command_play();
  } catch (const std::exception &ex) {
    die(ex.what());
  }
}
