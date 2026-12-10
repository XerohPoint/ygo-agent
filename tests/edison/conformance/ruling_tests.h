#pragma once
// 3xx: gaps left by the existing fixtures in https://www.edisonformat.com/rulings/relevant-errata
// 4xx: per-card rulings from https://www.edisonformat.com/rulings subpages, for cards chosen by
//      how many Format Library Edison decks run them.
#include "rule_tests.h"

namespace conformance {
inline const auto noop = [](const Event&) {};
inline std::string atk_text(Play& p, int player, int seq) { return std::to_string(p.d.query_value(player, LOCATION_MZONE, seq, QUERY_ATTACK)); }

// ---------------------------------------------------------------- Errata gaps
inline void ladd_sequential(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(light_dark_dragon, 0, 0);
  p.monster(jerry_beans, 0, 1);
  p.backrow(mirror_force, 0, 0);
  p.grave(sangan, 0);
  p.monster(blue_eyes, 1);
  p.pick(sangan);
  p.end();
  p.battle();
  p.attack(blue_eyes, light_dark_dragon);
  p.check(noop);
  p.start();
  setup(p.activated(light_dark_dragon), "LADD's trigger did not activate");
  int jerry_at = -1, mirror_at = -1, revive_at = -1;
  for (size_t i = 0; i < p.moves.size(); ++i) {
    const auto& m = p.moves[i];
    if (m.from.code == jerry_beans && m.to.location == LOCATION_GRAVE) jerry_at = int(i);
    if (m.from.code == mirror_force && m.to.location == LOCATION_GRAVE) mirror_at = int(i);
    if (m.from.code == sangan && m.to.location == LOCATION_MZONE) revive_at = int(i);
  }
  observed("Move order: other monster " + std::to_string(jerry_at) + ", S/T " + std::to_string(mirror_at) + ", revival " + std::to_string(revive_at));
  expect_rule(jerry_at >= 0 && mirror_at >= 0, "Errata: LADD destroys ALL cards you control");
  expect_rule(revive_at > jerry_at && revive_at > mirror_at, "Errata: LADD resolves sequentially; revival comes after destruction");
}
inline void phase_retry(ConfAssets& a, int rule, bool historical, bool trace, uint32_t actor, bool spirit, int mills) {
  Play p(a, rule, trace);
  if (spirit) p.hand(actor, 0); else p.monster(actor, 0);
  p.monster(light_dark_dragon, 1);
  for (int i = 0; i < mills; ++i) p.deck(blue_eyes, 0);
  if (spirit) p.summon(actor);
  p.end();
  p.stop_at_turn = 2;
  p.start();
  int activations = 0;
  for (const auto& l : p.links) if (l.code == actor) ++activations;
  int milled = 0;
  for (const auto& m : p.moves) if (m.from.location == LOCATION_DECK && m.to.location == LOCATION_GRAVE) ++milled;
  observed("Activations " + std::to_string(activations) + ", milled " + std::to_string(milled) + ", returned " + yn(p.zone_has(0, LOCATION_HAND, actor)));
  if (!historical) return;
  expect_rule(activations >= 2, "Errata: a phase-dependent mandatory trigger activates again after activation negation");
  if (spirit) expect_rule(p.zone_has(0, LOCATION_HAND, actor), "Errata: the Spirit keeps activating until it returns");
  else expect_rule(milled == mills, "Errata: the Lightsworn keeps activating until it mills");
}
inline void necrovalley_no_target(ConfAssets& a, int rule, bool trace, uint32_t spell, uint32_t revived, bool redmd) {
  Play p(a, rule, trace);
  p.field(necrovalley, 0);
  p.grave(revived, 0);
  if (redmd) p.monster(spell, 0, 1); else p.hand(spell, 0);
  p.activate(spell);
  p.pick(revived);
  p.start();
  setup(p.activated(spell), "Effect was not activated");
  observed("Revived monster on field " + yn(p.zone_has(0, LOCATION_MZONE, revived)) + "; negated " + std::to_string(p.disabled.size()));
  expect_rule(p.zone_has(0, LOCATION_MZONE, revived), "Errata: Necrovalley only negates effects that target");
}
inline void swap_same_copy(ConfAssets& a, int rule, bool historical, bool trace) {
  Play p(a, rule, trace);
  p.monster(swap_frog, 0, 0);
  p.monster(dupe, 0, 1);
  p.monster(jerry_beans, 0, 2);
  p.activate(swap_frog);
  p.pick(dupe);
  bool offered_again = true;
  p.check([&](const Event& e) { offered_again = Play::listed(e.idle[5], swap_frog); });
  p.start();
  setup(p.activated(swap_frog), "Swap Frog did not activate");
  setup(p.zone_has(0, LOCATION_HAND, dupe), "Dupe Frog was not returned");
  observed("Same Swap Frog offered again with another monster available: " + yn(offered_again));
  if (historical) expect_rule(!offered_again, "Errata: each Swap Frog can use its effect once per turn");
}
inline void herald_before_calculation(ConfAssets& a, int rule, bool trace, bool catastor_case) {
  Play p(a, rule, trace);
  auto in_damage = [&p] { return p.d.phase() == PHASE_DAMAGE; };
  p.hand(herald, 1);
  p.hand(watapon, 1);
  if (catastor_case) {
    p.monster(catastor, 0);
    p.monster(jerry_beans, 1);
    p.end();
    p.end();
    p.battle();
    p.attack(catastor, jerry_beans);
    p.chain_when(herald, [&p] { return p.activated(catastor); });
  } else {
    p.monster(blue_eyes, 0);
    p.hand(honest, 0);
    p.monster(bazoo, 1);
    p.end();
    p.end();
    p.battle();
    p.attack(blue_eyes, bazoo);
    p.chain_when(honest, in_damage);
    p.chain_when(herald, [&p] { return p.activated(honest); });
  }
  p.check(noop);
  p.pick(herald, 1).pick(watapon, 1);
  p.start();
  const uint32_t actor = catastor_case ? catastor : honest;
  setup(p.activated(actor), "Monster effect did not activate in the Damage Step");
  observed("Actor phase " + std::to_string(p.links.at(p.link_index(actor)).phase) + ", Herald offered " + yn(p.offered(herald, 1)) + ";" + p.chain_text());
  expect_rule(p.activated(herald), "Rule 8: monster effects that negate activations can activate at any point in the Damage Step");
}
inline void mausoleum_uses_normal(ConfAssets& a, int rule, bool historical, bool trace) {
  Play p(a, rule, trace);
  p.field(mausoleum, 0);
  p.hand(caius, 0);
  p.hand(bazoo, 0);
  bool normal_still_offered = true;
  p.activate(mausoleum);
  p.pick(caius);
  p.check([&](const Event& e) { normal_still_offered = Play::listed(e.idle[0], bazoo) || Play::listed(e.idle[3], bazoo); });
  p.start();
  setup(p.zone_has(0, LOCATION_MZONE, caius), "Caius was not Summoned through Mausoleum");
  observed("LP " + std::to_string(p.d.lp(0)) + ", another Normal Summon or Set offered " + yn(normal_still_offered));
  if (historical) expect_rule(!normal_still_offered, "Errata: Mausoleum uses your Normal Summon / Set for the turn");
}
inline void storm_equipped_union(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(cyber_dragon, 1, 0);
  p.monster(gearframe, 1, 1);
  p.backrow(my_body, 1, 2);
  p.hand(heavy_storm, 0);
  p.end();
  p.activate(gearframe).pick(cyber_dragon);
  p.end();
  p.activate(heavy_storm);
  p.start();
  setup(p.activated(heavy_storm), "Heavy Storm did not activate");
  setup(p.link_index(heavy_storm) > p.link_index(gearframe), "Gearframe must be equipped first");
  observed("My Body offered " + yn(p.offered(my_body, 1)));
  expect_rule(!p.offered(my_body, 1), "My Body ruling: cannot negate Heavy Storm that would destroy a monster treated as an Equip Spell");
}
inline void armory_otk(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(armory_arm, 0, 0);
  p.monster(colossal, 0, 1);
  p.monster(archfiend_soldier, 1, 0);
  p.accept(colossal);
  for (int i = 0; i < 3; ++i) p.chain(colossal);
  p.pick(archfiend_soldier);
  p.end();
  p.end();
  p.activate(armory_arm);
  p.battle();
  int attacks = 0;
  bool no_attacker = false;
  p.hook = [&](const Event& e) {
    if (e.kind != MSG_SELECT_BATTLECMD) return false;
    p.actions.clear();
    const int i = Play::index_of(e.idle[0], colossal);
    if (i < 0) { no_attacker = true; return false; }
    ++attacks;
    p.pick(archfiend_soldier);
    p.d.respond((i << 16) | 1);
    return true;
  };
  p.stop = [&](const Event& e) { return e.kind == MSG_SELECT_BATTLECMD && Play::index_of(e.idle[0], colossal) < 0; };
  p.start();
  observed("Attacks " + std::to_string(attacks) + ", winner " + std::to_string(p.winner) + ", P1 LP " + std::to_string(p.d.lp(1)) + ", P0 LP " + std::to_string(p.d.lp(0)) +
           ", Colossal on field " + yn(p.zone_has(0, LOCATION_MZONE, colossal)) + ", Armory on field " + yn(p.zone_has(0, LOCATION_SZONE, armory_arm)) + ";" + p.chain_text());
  setup(p.activated(armory_arm), "Armory Arm was not activated");
  setup(attacks >= 1, "Colossal never attacked");
  expect_rule(p.winner == 0, "Errata: the Colossal Fighter + Armory Arm OTK works (three 2800 burns)");
}

// ---------------------------------------------------------------- Per-card rulings
inline void stardust_in_damage_step(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(stardust, 0);
  p.set_monster(ryko, 1);
  for (int i = 0; i < 3; ++i) p.deck(blue_eyes, 1);
  p.yesno_answers = {1};
  p.pick(stardust, 0);
  p.end();
  p.end();
  p.battle();
  p.attack(stardust, ryko);
  p.check(noop);
  p.start();
  setup(p.activated(ryko), "Ryko did not activate");
  observed("Stardust offered " + yn(p.offered(stardust, 0)));
  expect_rule(p.offered(stardust, 0), "Stardust ruling: negates activations that destroy, even in the Damage Step");
}
inline void ddv_response(ConfAssets& a, int rule, bool trace, uint32_t responder, bool responder_is_monster, bool face_up, bool expected) {
  Play p(a, rule, trace);
  if (responder_is_monster) p.monster(responder, 0, 2); else p.backrow(responder, 0, 2);
  p.add(sangan, 0, LOCATION_MZONE, 0, face_up ? POS_FACEUP_ATTACK : POS_FACEDOWN_DEFENSE);
  p.monster(dark_armed, 1, 0);
  p.backrow(ddv, 1);
  p.end();
  p.activate(ddv);
  p.pick(dark_armed);
  p.start();
  setup(p.activated(ddv), "Deck Devastation Virus did not activate");
  observed("Responder offered " + yn(p.offered(responder, 0)));
  expect_rule(p.offered(responder, 0) == expected, expected ? "Ruling: this card CAN respond to Deck Devastation Virus" : "Ruling: this card CANNOT respond when only face-down monsters would be destroyed");
}
inline void stardust_oppression(ConfAssets& a, int rule, bool trace, bool pending_summon) {
  Play p(a, rule, trace);
  p.monster(stardust, 0, 0);
  p.faceup_st(oppression, 1);
  if (pending_summon) {
    p.hand(chaos_sorcerer, 0);
    p.grave(blue_eyes, 0);
    p.grave(sangan, 0);
    p.spsummon(chaos_sorcerer);
  } else {
    p.backrow(call_haunted, 0);
    p.grave(bazoo, 0);
    p.activate(call_haunted).pick(bazoo);
  }
  p.chain(oppression);
  p.start();
  setup(p.activated(oppression), "Oppression's effect did not activate");
  observed("Stardust offered " + yn(p.offered(stardust, 0)) + ";" + p.chain_text());
  expect_rule(p.offered(stardust, 0) == !pending_summon, pending_summon
      ? "Stardust ruling: cannot negate Oppression when it would negate a Special Summon"
      : "Stardust ruling: can negate Oppression when it would destroy a card on the field");
}
inline void stardust_revival_needs_resolution(ConfAssets& a, int rule, bool trace, bool negated) {
  Play p(a, rule, trace);
  p.monster(stardust, 0);
  p.hand(dark_hole, 1);
  if (negated) { p.backrow(wrath, 1); p.hand(jerry_beans, 1); }
  p.monster(bazoo, 1);
  p.chain(stardust);
  if (negated) p.chain_when(wrath, [&p] { return p.activated(stardust); });
  p.accept(stardust);
  p.end();
  p.activate(dark_hole);
  p.end();
  p.stop_at_turn = 3;
  p.start();
  setup(p.activated(stardust), "Stardust did not negate");
  int activations = 0;
  for (const auto& l : p.links) if (l.code == stardust) ++activations;
  observed("Stardust activations " + std::to_string(activations) + ", on field " + yn(p.zone_has(0, LOCATION_MZONE, stardust)) + ";" + p.chain_text());
  if (negated) expect_rule(activations == 1 && !p.zone_has(0, LOCATION_MZONE, stardust), "Stardust ruling: revival only if (1) resolved");
  else expect_rule(p.zone_has(0, LOCATION_MZONE, stardust), "Stardust ruling: revival after (1) resolved");
}
inline void rose_flip(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(black_rose, 0);
  p.grave(jerry_beans, 0);
  p.set_monster(ryko, 1);
  for (int i = 0; i < 3; ++i) p.deck(blue_eyes, 1);
  p.activate(black_rose, 0);
  p.pick(jerry_beans).pick(ryko);
  p.start();
  setup(p.zone_has(0, LOCATION_REMOVED, jerry_beans), "Black Rose cost was not paid");
  observed("Ryko activated " + yn(p.activated(ryko)) + ", Ryko ATK " + (p.zone_has(1, LOCATION_MZONE, ryko) ? atk_text(p, 1, 0) : "n/a"));
  expect_rule(p.activated(ryko), "Black Rose ruling: a face-down target's Flip Effect activates after this resolves");
  expect_rule(p.zone_has(1, LOCATION_MZONE, ryko) && p.d.query_value(1, LOCATION_MZONE, 0, QUERY_ATTACK) == 0, "Black Rose ruling: target ATK becomes 0");
}
inline void brionac_macro(ConfAssets& a, int rule, bool trace) {
  for (bool macro : {false, true}) {
    Play p(a, rule, trace);
    p.monster(brionac, 0);
    p.hand(jerry_beans, 0);
    p.monster(bazoo, 1);
    if (macro) p.faceup_st(macro_cosmos, 1);
    bool offered = false;
    p.check([&](const Event& e) { offered = Play::listed(e.idle[5], brionac); });
    p.start();
    observed("Macro Cosmos " + yn(macro) + ": Brionac offered " + yn(offered));
    if (!macro) setup(offered, "Brionac must be available without Macro Cosmos");
    else expect_rule(!offered, "Brionac ruling: cannot be activated while Macro Cosmos is active");
  }
}
inline void catastor_case(ConfAssets& a, int rule, bool trace, int mode) {
  Play p(a, rule, trace);
  p.monster(catastor, 0);
  uint32_t target = jerry_beans;
  if (mode == 0) p.set_monster(jerry_beans, 1);
  if (mode == 1) p.monster(jerry_beans, 1);
  if (mode == 2) { p.monster(light_dark_dragon, 1); target = light_dark_dragon; }
  p.end();
  p.end();
  p.battle();
  p.attack(catastor, target);
  p.check(noop);
  p.start();
  observed("Catastor activated " + yn(p.activated(catastor)) + ";" + p.chain_text());
  if (mode == 0) expect_rule(!p.activated(catastor), "Catastor ruling: does not activate when attacking a face-down monster");
  else expect_rule(p.activated(catastor), mode == 1 ? "Catastor: activates against a face-up non-DARK monster" : "Catastor ruling: activates against a monster with multiple Attributes such as LADD");
}
inline void goyo_equal_atk(ConfAssets& a, int rule, bool trace) {
  {
    Play c(a, rule, trace);
    c.monster(goyo, 0);
    c.monster(jerry_beans, 1);
    c.accept(goyo);
    c.end();
    c.end();
    c.battle();
    c.attack(goyo, jerry_beans);
    c.check(noop);
    c.start();
    observed("Control, ordinary destruction: Goyo offered " + yn(c.offered(goyo, 0)));
    setup(c.offered(goyo, 0), "Control: Goyo must trigger on an ordinary battle destruction");
  }
  Play p(a, rule, trace);
  p.monster(goyo, 0);
  p.monster(colossal, 1);
  p.accept(goyo);
  p.end();
  p.end();
  p.battle();
  p.attack(goyo, colossal);
  p.check(noop);
  p.start();
  setup(p.zone_has(0, LOCATION_GRAVE, goyo) && p.zone_has(1, LOCATION_GRAVE, colossal), "Both must be destroyed");
  observed("Goyo offered " + yn(p.offered(goyo, 0)));
  expect_rule(!p.offered(goyo, 0), "Goyo ruling: does not activate when it battled equal ATK and both were destroyed");
}
inline void goyo_ryko(ConfAssets& a, int rule, bool trace) {
  {
    Play c(a, rule, trace);
    c.monster(goyo, 0);
    c.monster(jerry_beans, 1);
    c.accept(goyo);
    c.end();
    c.end();
    c.battle();
    c.attack(goyo, jerry_beans);
    c.check(noop);
    c.start();
    observed("Control, ordinary destruction: Goyo offered " + yn(c.offered(goyo, 0)));
    setup(c.offered(goyo, 0), "Control: Goyo must trigger on an ordinary battle destruction");
  }
  Play p(a, rule, trace);
  p.monster(goyo, 0);
  p.set_monster(ryko, 1);
  for (int i = 0; i < 3; ++i) p.deck(blue_eyes, 1);
  p.yesno_answers = {1};
  p.pick(goyo, 0);
  p.accept(goyo);
  p.end();
  p.end();
  p.battle();
  p.attack(goyo, ryko);
  p.check(noop);
  p.start();
  setup(p.activated(ryko), "Ryko did not activate");
  setup(p.zone_has(0, LOCATION_GRAVE, goyo), "Ryko did not destroy Goyo");
  observed("Goyo offered " + yn(p.offered(goyo, 0)));
  expect_rule(!p.offered(goyo, 0), "Goyo ruling: does not activate if removed from the field by a Flip Effect");
}
inline void gale_locks_atk(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(gale, 0, 0);
  p.backrow(mst, 0, 0);
  p.monster(blue_eyes, 1, 0);
  p.hand(axe_despair, 1);
  p.end();
  p.activate(axe_despair).pick(blue_eyes);
  p.end();
  p.activate(gale).pick(blue_eyes);
  p.activate(mst).pick(axe_despair);
  p.start();
  setup(p.zone_has(1, LOCATION_GRAVE, axe_despair), "Axe was not destroyed");
  observed("Blue-Eyes ATK " + atk_text(p, 1, 0));
  expect_rule(p.d.query_value(1, LOCATION_MZONE, 0, QUERY_ATTACK) == 2000, "Gale ruling Ex.2: Blue-Eyes with Axe halves to 2000 and stays there after Axe is destroyed");
}
inline void torrential_in_damage(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(blue_eyes, 0);
  p.backrow(torrential, 0);
  p.monster(tomato, 1);
  p.deck(sangan, 1);
  p.accept(tomato).pick(sangan);
  p.end();
  p.end();
  p.battle();
  p.attack(blue_eyes, tomato);
  p.check(noop);
  p.start();
  setup(p.zone_has(1, LOCATION_MZONE, sangan), "Tomato did not recruit");
  bool in_damage = false;
  for (const auto& o : p.offers) if (o.code == torrential && o.phase == PHASE_DAMAGE) in_damage = true;
  observed("Torrential offered in the Damage Step " + yn(in_damage));
  expect_rule(!in_damage, "Torrential ruling: cannot be activated during the Damage Step");
}
inline void brain_full_zones(ConfAssets& a, int rule, bool trace) {
  for (int count : {4, 5}) {
    Play p(a, rule, trace);
    for (int i = 0; i < count; ++i) p.monster(jerry_beans, 0, i);
    p.monster(bazoo, 1);
    p.hand(brain, 0);
    bool offered = false;
    p.check([&](const Event& e) { offered = Play::listed(e.idle[5], brain); });
    p.start();
    observed(std::to_string(count) + " monsters: Brain Control offered " + yn(offered));
    if (count == 4) setup(offered, "Brain Control must be available with a free Monster Zone");
    else expect_rule(!offered, "Brain Control ruling: cannot be activated if your Monster Card Zones are all occupied");
  }
}
inline void gorz_after_caius(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0);
  p.hand(caius, 0);
  p.monster(sangan, 1, 0);
  p.hand(gorz, 1);
  p.chain(gorz).accept(gorz);
  p.yesno_answers = {1};
  p.summon(caius);
  p.pick(jerry_beans).pick(sangan);
  p.start();
  setup(p.zone_has(1, LOCATION_REMOVED, sangan), "Sangan was not banished");
  setup(!p.damage.empty(), "Caius inflicted no damage");
  observed("Gorz offered " + yn(p.offered(gorz, 1)));
  expect_rule(p.offered(gorz, 1), "Gorz ruling: can activate after Caius banishes your only card and inflicts 1000");
}
inline void gorz_not_direct(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0);
  p.hand(gorz, 0);
  p.monster(blue_eyes, 1);
  p.end();
  p.battle();
  p.attack(blue_eyes, jerry_beans);
  p.check(noop);
  p.start();
  setup(!p.damage.empty(), "No battle damage");
  observed("Gorz offered " + yn(p.offered(gorz, 0)));
  expect_rule(!p.offered(gorz, 0), "Gorz ruling: cannot activate if battle damage was dealt while your monster battled");
}
inline void gorz_tragoedia(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.hand(gorz, 0);
  p.hand(tragoedia, 0);
  p.monster(blue_eyes, 1);
  p.chain(gorz).accept(gorz);
  p.end();
  p.battle();
  p.attack(blue_eyes);
  p.check(noop);
  p.start();
  setup(p.activated(gorz), "Gorz did not activate");
  bool chained = false;
  for (const auto& o : p.offers) if (o.code == tragoedia && o.depth >= 1) chained = true;
  observed("Tragoedia offered as a response to Gorz " + yn(chained) + ";" + p.chain_text());
  expect_rule(!chained, "Gorz ruling: you cannot activate Gorz's effect and chain the effect of Tragoedia");
}
inline void gorz_token_window(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.hand(gorz, 0);
  p.monster(blue_eyes, 1);
  p.faceup_st(oppression, 1, 0);
  p.backrow(torrential, 1, 1);
  p.chain(gorz).accept(gorz);
  p.end();
  p.battle();
  p.attack(blue_eyes);
  p.check(noop);
  p.start();
  setup(p.zone_has(0, LOCATION_MZONE, gorz), "Gorz was not Summoned");
  bool oppression_ds = false, torrential_ds = false;
  for (const auto& o : p.offers) {
    if (o.phase != PHASE_DAMAGE && o.phase != PHASE_DAMAGE_CAL) continue;
    if (o.code == oppression) oppression_ds = true;
    if (o.code == torrential) torrential_ds = true;
  }
  observed("In the Damage Step: Oppression offered " + yn(oppression_ds) + ", Torrential offered " + yn(torrential_ds) + ", P0 monsters " + std::to_string(p.d.count(0, LOCATION_MZONE)));
  expect_rule(!oppression_ds, "Gorz ruling: (2A) cannot be negated by Royal Oppression");
  expect_rule(!torrential_ds, "Gorz ruling: Torrential Tribute cannot activate");
}
inline void chimeratech_facedown(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.set_monster(cyber_dragon, 0, 0);
  p.set_monster(cyber_dragon, 0, 1);
  p.extra(chimeratech, 0);
  bool offered = false;
  p.check([&](const Event& e) { offered = Play::listed(e.idle[1], chimeratech); });
  p.start();
  observed("Offered with face-down materials: " + yn(offered));
  expect_rule(offered, "Chimeratech ruling: can be Special Summoned by sending face-down materials you control");
}
inline void chimeratech_drain(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(cyber_dragon, 0, 0);
  p.monster(cyber_dragon, 0, 1);
  p.extra(chimeratech, 0);
  p.faceup_st(skill_drain, 1);
  p.backrow(mst, 0);
  p.spsummon(chimeratech);
  p.check(noop);
  p.activate(mst).pick(skill_drain);
  p.start();
  setup(p.zone_has(0, LOCATION_MZONE, chimeratech), "Chimeratech was not Summoned");
  setup(p.zone_has(1, LOCATION_GRAVE, skill_drain), "Skill Drain was not destroyed");
  auto zones = p.zone(0, LOCATION_MZONE);
  int seq = zones.at(0)->current.sequence;
  observed("ATK after Skill Drain left: " + atk_text(p, 0, seq));
  expect_rule(p.d.query_value(0, LOCATION_MZONE, seq, QUERY_ATTACK) == 0, "Chimeratech ruling: Skill Drain makes its ATK 0, even if Skill Drain is later destroyed");
}
inline void prison_book(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(blue_eyes, 1);
  p.monster(jerry_beans, 0);
  p.backrow(dimensional_prison, 0, 0);
  p.backrow(book_moon, 0, 1);
  p.chain_when(dimensional_prison, [&p] { return p.seen(MSG_ATTACK); });
  p.chain_when(book_moon, [&p] { return p.activated(dimensional_prison); });
  p.pick(blue_eyes);
  p.end();
  p.battle();
  p.attack(blue_eyes, jerry_beans);
  p.check(noop);
  p.start();
  setup(p.activated(dimensional_prison) && p.activated(book_moon), "Chain did not form");
  observed("Blue-Eyes banished " + yn(p.zone_has(1, LOCATION_REMOVED, blue_eyes)) + ", on field " + yn(p.zone_has(1, LOCATION_MZONE, blue_eyes)));
  expect_rule(p.zone_has(1, LOCATION_MZONE, blue_eyes), "Dimensional Prison ruling: Book of Moon chained means the monster is not removed");
}
inline void bottomless_chain_summon(ConfAssets& a, int rule, bool trace, bool first_link_summons) {
  Play p(a, rule, trace);
  p.backrow(bottomless, 1);
  p.backrow(call_haunted, 0, 0);
  p.grave(bazoo, 0);
  if (first_link_summons) { p.hand(monster_reborn, 0); p.grave(blue_eyes, 0); p.activate(monster_reborn).pick(blue_eyes); }
  else { p.hand(rota, 0); p.deck(exiled_force, 0); p.activate(rota).pick(exiled_force); }
  // chain_when, not chain: Set Call is also offered in the Draw Phase, where it would be Chain Link 1.
  const uint32_t first_link = first_link_summons ? monster_reborn : rota;
  p.chain_when(call_haunted, [&p, first_link] { return p.activated(first_link); }).pick(bazoo);
  p.chain(bottomless);
  p.start();
  setup(p.activated(call_haunted), "Call of the Haunted did not chain");
  setup(p.link_index(call_haunted) == 1, "Call of the Haunted was not Chain Link 2");
  setup(p.zone_has(0, LOCATION_MZONE, bazoo) || p.zone_has(0, LOCATION_REMOVED, bazoo), "Bazoo was not revived");
  observed("Bottomless offered " + yn(p.offered(bottomless, 1)) + ", Bazoo banished " + yn(p.zone_has(0, LOCATION_REMOVED, bazoo)) + ", Blue-Eyes banished " + yn(p.zone_has(0, LOCATION_REMOVED, blue_eyes)));
  if (first_link_summons) {
    expect_rule(p.activated(bottomless), "Bottomless ruling: can activate after the Chain, against the monster Summoned in Chain Link 1");
    expect_rule(p.zone_has(0, LOCATION_REMOVED, blue_eyes) && !p.zone_has(0, LOCATION_REMOVED, bazoo), "Bottomless ruling: destroys the monster Summoned in Chain Link 1 only");
  } else {
    expect_rule(!p.offered(bottomless, 1), "Bottomless ruling: cannot activate if a monster is Summoned as Chain Link 2+");
  }
}
// A Special Summon as Chain Link 2 with a further link resolving after it: the same
// question as 424 for Torrential Tribute. Test 069 covers only a Normal Summon.
inline void torrential_after_cl2_special(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.backrow(torrential, 1);
  p.backrow(call_haunted, 0, 0);
  p.grave(bazoo, 0);
  p.hand(rota, 0);
  p.deck(exiled_force, 0);
  p.activate(rota).pick(exiled_force);
  // chain_when, not chain: Set Call is also offered in the Draw Phase, where it would be Chain Link 1.
  p.chain_when(call_haunted, [&p] { return p.activated(rota); }).pick(bazoo);
  p.start();
  setup(p.activated(call_haunted), "Call of the Haunted did not chain");
  setup(p.link_index(call_haunted) == 1, "Call of the Haunted was not Chain Link 2");
  setup(p.zone_has(0, LOCATION_MZONE, bazoo), "Bazoo was not revived");
  bool after_chain = false;
  for (const auto& o : p.offers) if (o.code == torrential && o.depth == 0) after_chain = true;
  observed("Torrential offered at Chain Link 1 after the Chain: " + yn(after_chain));
  expect_rule(!after_chain, "Missing the Timing page: a Summon as Chain Link 2+ is not the last thing to happen, so no Summon response window opens");
}
inline void dad_call(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.hand(dark_armed, 0);
  for (int i = 0; i < 3; ++i) p.grave(sangan, 0);
  p.hand(dark_hole, 0);
  p.backrow(call_haunted, 0);
  p.spsummon(dark_armed);
  p.check(noop);
  p.activate(dark_hole);
  bool dad_listed = true;
  p.check(noop);
  p.activate(call_haunted);
  p.hook = [&](const Event& e) {
    if (e.kind == MSG_SELECT_CARD && p.activated(dark_hole) && !p.activated(call_haunted)) dad_listed = false;
    if (e.kind == MSG_SELECT_CARD) { if (Play::listed(e.cards, dark_armed)) dad_listed = true; else dad_listed = false; }
    return false;
  };
  p.check(noop);
  p.start();
  setup(p.zone_has(0, LOCATION_GRAVE, dark_armed) || p.activated(call_haunted), "Dark Armed was not destroyed");
  observed("Dark Armed offered as a Call target " + yn(dad_listed));
  expect_rule(!dad_listed, "Dark Armed ruling: cannot be Special Summoned from the Graveyard by Call, even if properly Summoned beforehand");
}
inline void dad_repeat(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(dark_armed, 0);
  for (int i = 0; i < 2; ++i) p.grave(sangan, 0);
  p.backrow(mst, 1, 0);
  p.backrow(wrath, 1, 1);
  p.activate(dark_armed).pick(sangan).pick(mst);
  p.activate(dark_armed).pick(sangan).pick(wrath);
  p.start();
  int count = 0;
  for (const auto& l : p.links) if (l.code == dark_armed) ++count;
  observed("Activations " + std::to_string(count));
  expect_rule(count == 2, "Dark Armed ruling: its Ignition Effect can be activated multiple times in a single turn");
}
inline void solemn_rounding(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace, 0, 0, {8000, 7001});
  p.hand(bazoo, 0);
  p.backrow(solemn, 1);
  p.chain(solemn);
  p.summon(bazoo);
  p.start();
  setup(p.activated(solemn), "Solemn did not activate");
  observed("P1 LP after paying half of 7001: " + std::to_string(p.d.lp(1)));
  expect_rule(p.d.lp(1) == 3501, "Solemn ruling: paying half; a fraction leaves your Life Points rounded up");
}
inline void dust_tornado_set(ConfAssets& a, int rule, bool trace, bool target_survives_as_continuous) {
  Play p(a, rule, trace);
  p.backrow(dust_tornado, 0, 0);
  p.hand(mirror_force, 0);
  p.yesno_answers = {1};
  if (target_survives_as_continuous) {
    p.backrow(skill_drain, 1, 0);
    p.chain_when(skill_drain, [&p] { return p.activated(dust_tornado); });
    p.pick(skill_drain);
  } else {
    p.backrow(mst, 1, 0);
    p.backrow(jar, 1, 1);
    p.chain_when(mst, [&p] { return p.activated(dust_tornado); });
    p.pick(jar).pick(jar);
  }
  p.activate(dust_tornado);
  p.start();
  setup(p.activated(dust_tornado), "Dust Tornado did not activate");
  const bool set_done = p.zone_has(0, LOCATION_SZONE, mirror_force);
  observed("Mirror Force Set " + yn(set_done) + ";" + p.chain_text());
  if (target_survives_as_continuous) {
    setup(p.zone_has(1, LOCATION_GRAVE, skill_drain), "Skill Drain was not destroyed");
    expect_rule(set_done, "Dust Tornado ruling: if the target was activated it is still destroyed, so you may Set");
  } else {
    setup(p.activated(mst), "MST did not chain");
    expect_rule(!set_done, "Dust Tornado ruling: if the opponent destroys the target in response, you cannot Set");
  }
}
inline void dark_end_book(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(dark_end, 0);
  p.monster(blue_eyes, 1);
  p.backrow(book_moon, 1);
  p.activate(dark_end).pick(blue_eyes);
  p.chain_when(book_moon, [&p] { return p.activated(dark_end); });
  p.pick(dark_end);
  p.start();
  setup(p.activated(book_moon), "Book of Moon did not chain");
  observed("Blue-Eyes in GY " + yn(p.zone_has(1, LOCATION_GRAVE, blue_eyes)));
  expect_rule(!p.zone_has(1, LOCATION_GRAVE, blue_eyes), "Dark End ruling: if it cannot lose 500 ATK and DEF because it was flipped face-down, the target is not sent");
}
inline void oppression_debris(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.hand(debris_dragon, 0);
  p.grave(lonefire, 0);
  p.faceup_st(oppression, 1);
  p.accept(debris_dragon);
  p.chain(debris_dragon);
  p.chain_when(oppression, [&p] { return p.activated(debris_dragon); });
  p.pick(lonefire);
  p.summon(debris_dragon);
  p.start();
  setup(p.activated(debris_dragon), "Debris Dragon did not activate");
  observed("Oppression offered " + yn(p.offered(oppression, 1)) + ", Lonefire on field " + yn(p.zone_has(0, LOCATION_MZONE, lonefire)));
  expect_rule(p.activated(oppression), "Oppression ruling: can respond to a card/effect that would perform a Special Summon such as Debris Dragon");
}
inline void gardna_next_attack(ConfAssets& a, int rule, bool trace, int copies) {
  Play p(a, rule, trace);
  for (int i = 0; i < copies; ++i) p.grave(necro_gardna, 0);
  p.monster(blue_eyes, 1, 0);
  p.monster(bazoo, 1, 1);
  auto before_attack = [&p] { return p.d.phase() == PHASE_BATTLE_START; };
  for (int i = 0; i < copies; ++i) p.chain_when(necro_gardna, before_attack);
  p.end();
  p.battle();
  p.attack(blue_eyes);
  if (copies == 2) p.attack(bazoo);
  p.check(noop);
  p.start();
  int count = 0;
  for (const auto& l : p.links) if (l.code == necro_gardna) ++count;
  setup(count == copies, "Necro Gardna was not activated " + std::to_string(copies) + " times");
  observed("Gardna activations " + std::to_string(count) + ", damage events " + std::to_string(p.damage.size()) + ", P0 LP " + std::to_string(p.d.lp(0)));
  if (copies == 1) expect_rule(p.damage.empty(), "Necro Gardna ruling: activated before the attack, it negates the next attack");
  else expect_rule(p.damage.size() == 1 && p.d.lp(0) == 8000 - 1600, "Necro Gardna ruling: multiple copies all negate only the next attack");
}
inline void trooper_destroyed(ConfAssets& a, int rule, bool trace, bool face_down, bool stolen) {
  Play p(a, rule, trace);
  if (face_down) p.set_monster(card_trooper, 0); else p.monster(card_trooper, 0);
  p.deck(blue_eyes, 0);
  p.hand(dark_hole, 1);
  p.end();
  if (stolen) { p.hand(brain, 1); p.activate(brain).pick(card_trooper); }
  p.activate(dark_hole);
  p.start();
  setup(p.zone_has(0, LOCATION_GRAVE, card_trooper), "Card Trooper was not destroyed");
  observed("Card Trooper activated " + yn(p.activated(card_trooper)));
  expect_rule(p.activated(card_trooper) == !stolen, stolen ? "Card Trooper ruling: does not activate if destroyed while under the opponent's control" : "Card Trooper ruling: activates if destroyed while face-down");
}
inline void plague_case(ConfAssets& a, int rule, bool trace, int mode) {
  Play p(a, rule, trace);
  p.grave(plaguespreader, 0);
  p.hand(jerry_beans, 0);
  if (mode == 2) p.field(necrovalley, 0);
  p.activate(plaguespreader);
  p.pick(jerry_beans);
  if (mode == 0) {
    p.hand(caius, 1);
    p.monster(bazoo, 1);
    p.end();
    p.yesno_answers = {1};
    p.summon(caius);
    p.pick(bazoo).pick(plaguespreader);
  } else if (mode == 1) {
    p.hand(book_moon, 0);
    p.hand(dark_hole, 0);
    p.activate(book_moon).pick(plaguespreader);
    p.activate(dark_hole);
  }
  p.start();
  setup(p.activated(plaguespreader), "Plaguespreader did not activate");
  if (mode == 0) {
    setup(p.zone_has(0, LOCATION_REMOVED, plaguespreader), "Plaguespreader was not banished");
    observed("Damage events " + std::to_string(p.damage.size()));
    expect_rule(p.damage.empty(), "Plaguespreader ruling: Caius inflicts no damage since its Condition banishes it");
  } else if (mode == 1) {
    observed("Plaguespreader in GY " + yn(p.zone_has(0, LOCATION_GRAVE, plaguespreader)) + ", banished " + yn(p.zone_has(0, LOCATION_REMOVED, plaguespreader)));
    expect_rule(p.zone_has(0, LOCATION_GRAVE, plaguespreader), "Plaguespreader ruling: the banish effect disappears if it is flipped face-down");
  } else {
    observed("Plaguespreader on field " + yn(p.zone_has(0, LOCATION_MZONE, plaguespreader)));
    expect_rule(p.zone_has(0, LOCATION_MZONE, plaguespreader), "Plaguespreader ruling: does not target, so it is not negated by Necrovalley");
  }
}
inline void caius_bottomless(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0);
  p.hand(caius, 0);
  p.monster(blue_eyes, 1, 0);
  p.backrow(bottomless, 1, 0);
  p.chain_when(bottomless, [&p] { return p.activated(caius); });
  p.yesno_answers = {1};
  p.summon(caius);
  p.pick(jerry_beans).pick(blue_eyes);
  p.start();
  setup(p.activated(caius), "Caius did not activate");
  observed("Bottomless offered " + yn(p.offered(bottomless, 1)) + ", Caius banished " + yn(p.zone_has(0, LOCATION_REMOVED, caius)) + ", target banished " + yn(p.zone_has(1, LOCATION_REMOVED, blue_eyes)));
  expect_rule(p.activated(bottomless), "Caius ruling: Bottomless is placed on the Chain after the Monarch's effect");
  expect_rule(p.zone_has(1, LOCATION_REMOVED, blue_eyes), "Caius ruling: destroying the Monarch with Bottomless does not negate its effect");
}
inline void fader_caius(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(blue_eyes, 0, 0);
  p.hand(caius, 0);
  p.hand(battle_fader, 1);
  p.chain(battle_fader).accept(battle_fader);
  p.end();
  p.end();
  p.battle();
  p.attack(blue_eyes);
  // Battle Fader ends the Battle Phase, so the next prompt is Main Phase 2.
  p.yesno_answers = {1};
  p.summon(caius);
  p.pick(blue_eyes).pick(battle_fader);
  p.start();
  setup(p.activated(battle_fader), "Battle Fader did not activate");
  setup(p.zone_has(1, LOCATION_REMOVED, battle_fader), "Battle Fader was not banished");
  observed("Damage events " + std::to_string(p.damage.size()));
  expect_rule(p.damage.empty(), "Caius ruling: no damage when a DARK monster is banished by a Condition, such as Battle Fader");
}
inline void ryko_miss_timing(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.set_monster(ryko, 0);
  p.monster(dupe, 1);
  p.deck(treeborn, 1);
  for (int i = 0; i < 3; ++i) p.add(peten, 0, LOCATION_DECK, SEQ_DECKTOP, POS_FACEDOWN_DEFENSE);
  p.add(peten, 0, LOCATION_DECK, SEQ_DECKTOP, POS_FACEDOWN_DEFENSE);
  p.yesno_answers = {1};
  p.pick(dupe, 1);
  p.reposition(ryko);
  p.start();
  setup(p.activated(ryko), "Ryko did not activate");
  setup(p.zone_has(1, LOCATION_GRAVE, dupe), "Dupe Frog was not destroyed");
  observed("Dupe offered " + yn(p.offered(dupe, 1)) + ", Peten offered " + yn(p.offered(peten, 0)));
  expect_rule(!p.offered(dupe, 1), "Ryko ruling: milling is always last, so a When-you-can target misses the timing");
  expect_rule(p.offered(peten, 0), "Ryko ruling: a milled Peten may activate");
}
inline void rug_ignition(ConfAssets& a, int rule, bool historical, bool trace, bool use_ignition) {
  // The Rug negates only an effect that activates on a Normal Summon, so Armageddon Knight
  // is the positive control proving the Set card is usable in this fixture.
  Play p(a, rule, trace);
  const uint32_t actor = use_ignition ? bazoo : armageddon_knight;
  p.hand(actor, 0);
  p.grave(blue_eyes, 0);
  p.deck(sangan, 0);
  p.backrow(pulling_rug, 1);
  p.chain(actor).accept(actor);
  p.pick(use_ignition ? blue_eyes : sangan);
  p.summon(actor);
  p.start();
  setup(p.moved(actor, LOCATION_MZONE, LOCATION_HAND), "Monster was not summoned");
  if (historical || !use_ignition) setup(p.activated(actor), "Monster effect did not activate");
  observed("Pulling the Rug offered " + yn(p.offered(pulling_rug, 1)) + ";" + p.chain_text());
  if (!historical) return;
  if (use_ignition) expect_rule(!p.offered(pulling_rug, 1), "Pulling the Rug ruling: cannot be activated in response to an Ignition Effect activated via Ignition Effect Priority");
  else expect_rule(p.offered(pulling_rug, 1), "Pulling the Rug: can respond to an effect that activates on a Normal Summon");
}
inline void sirocco_case(ConfAssets& a, int rule, bool trace, int mode) {
  Play p(a, rule, trace);
  p.monster(sirocco, 0, 0);
  p.monster(bora_spear, 0, 1);
  p.monster(blue_eyes, 1, 0);
  if (mode == 3) { p.backrow(wrath, 1); p.hand(jerry_beans, 1); p.chain_when(wrath, [&p] { return p.activated(sirocco); }); }
  p.end();
  p.end();
  std::set<uint32_t> attackers;
  bool mp2_offered = true;
  if (mode == 0) {
    p.battle();
    p.main2();
    p.check([&](const Event& e) { mp2_offered = Play::listed(e.idle[5], sirocco); });
  } else {
    p.activate(sirocco).pick(sirocco, 0);
    p.battle();
    p.check([&](const Event& e) { for (const auto& c : e.idle[0]) attackers.insert(c.code); });
  }
  p.start();
  if (mode == 0) {
    observed("Sirocco offered in Main Phase 2: " + yn(mp2_offered));
    expect_rule(!mp2_offered, "Sirocco ruling: cannot be activated during your Main Phase 2");
    return;
  }
  setup(p.activated(sirocco), "Sirocco did not activate");
  observed("Bora can attack " + yn(attackers.count(bora_spear) > 0) + ", Sirocco can attack " + yn(attackers.count(sirocco) > 0));
  if (mode == 1) expect_rule(!attackers.count(bora_spear), "Sirocco ruling: other monsters cannot attack this turn");
  else expect_rule(attackers.count(bora_spear) > 0, "Sirocco ruling: if the activation is negated, your other monsters may attack");
}
inline void vayu_crow(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.grave(vayu, 0);
  p.grave(sirocco, 0);
  p.extra(armed_wing, 0);
  p.hand(dd_crow, 1);
  p.activate(vayu);
  p.pick(sirocco);
  p.chain_when(dd_crow, [&p] { return p.activated(vayu); });
  p.pick(sirocco);
  p.start();
  setup(p.activated(vayu), "Vayu did not activate");
  setup(p.activated(dd_crow), "D.D. Crow did not chain");
  setup(p.zone_has(0, LOCATION_REMOVED, sirocco), "Crow did not banish the target");
  observed("Vayu in GY " + yn(p.zone_has(0, LOCATION_GRAVE, vayu)) + ", Armed Wing on field " + yn(p.zone_has(0, LOCATION_MZONE, armed_wing)));
  expect_rule(p.zone_has(0, LOCATION_GRAVE, vayu), "Vayu ruling: Vayu is not removed if its target was banished first");
  expect_rule(!p.zone_has(0, LOCATION_MZONE, armed_wing), "Vayu ruling: no Synchro Monster is Summoned");
}
inline void vayu_no_revival(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.grave(vayu, 0);
  p.grave(sirocco, 0);
  p.extra(armed_wing, 0);
  p.hand(dark_hole, 0);
  p.backrow(call_haunted, 0);
  p.activate(vayu);
  p.pick(sirocco);
  p.activate(dark_hole);
  bool call_offered = true;
  p.check([&](const Event& e) { call_offered = Play::listed(e.idle[5], call_haunted); });
  p.start();
  setup(p.activated(vayu), "Vayu did not activate");
  setup(p.zone_has(0, LOCATION_GRAVE, armed_wing), "Armed Wing was not destroyed");
  observed("Call of the Haunted offered with only Armed Wing as a monster in the GY: " + yn(call_offered));
  expect_rule(!call_offered, "Vayu ruling: the monster was not properly Synchro Summoned, so it cannot be Special Summoned from the Graveyard");
}
// D2 measured on the metagame's Graveyard Ignition Effects rather than the source's example.
inline void gy_ignition_window(ConfAssets& a, int rule, bool historical, bool trace, bool use_vayu) {
  Play p(a, rule, trace);
  const uint32_t actor = use_vayu ? vayu : plaguespreader;
  p.hand(bazoo, 0);
  p.grave(actor, 0);
  if (use_vayu) { p.grave(sirocco, 0); p.extra(armed_wing, 0); } else p.hand(jerry_beans, 0);
  p.hand(dd_crow, 1);
  p.chain(actor);
  p.pick(use_vayu ? sirocco : jerry_beans);
  p.summon(bazoo);
  bool idle_offers = false;
  p.check([&](const Event& e) { idle_offers = Play::listed(e.idle[5], actor); });
  p.start();
  setup(p.moved(bazoo, LOCATION_MZONE, LOCATION_HAND), "Bazoo was not summoned");
  observed("Offered in the Summon window " + yn(p.offered(actor, 0)) + ", usable from idle afterwards " + yn(idle_offers) + ";" + p.chain_text());
  setup(p.link_index(actor) == 0 || idle_offers, "Effect must be activatable at all in this fixture");
  if (historical) expect_rule(p.link_index(actor) == 0, "Rule 6: the turn player can activate this Graveyard Ignition Effect as Chain Link 1 in the Summon window");
}
// Neighbors of the Graveyard Ignition fix: declining still passes to the opponent, a hand
// Ignition Effect is also a monster's Ignition Effect, and a trigger still removes priority.
inline void gy_ignition_declined(ConfAssets& a, int rule, bool historical, bool trace) {
  Play p(a, rule, trace);
  p.hand(bazoo, 0);
  p.grave(plaguespreader, 0);
  p.hand(jerry_beans, 0);
  p.backrow(bottomless, 1);
  p.summon(bazoo);
  bool idle_offers = false;
  p.check([&](const Event& e) { idle_offers = Play::listed(e.idle[5], plaguespreader); });
  p.start();
  setup(p.moved(bazoo, LOCATION_MZONE, LOCATION_HAND), "Bazoo was not summoned");
  observed("Plaguespreader offered in the window " + yn(p.offered(plaguespreader, 0)) + ", Bottomless offered " + yn(p.offered(bottomless, 1)) + ", idle afterwards " + yn(idle_offers));
  expect_rule(p.offered(bottomless, 1), "Declining priority passes the Summon window to the opponent");
  expect_rule(idle_offers, "The effect stays available from idle after declining");
  if (historical) expect_rule(p.offered(plaguespreader, 0), "Rule 6: the Graveyard Ignition Effect is offered in the window");
}
inline void hand_ignition_window(ConfAssets& a, int rule, bool historical, bool trace) {
  Play p(a, rule, trace);
  p.hand(bazoo, 0);
  p.hand(thunder_dragon, 0);
  p.deck(thunder_dragon, 0);
  p.hand(dd_crow, 1);
  p.chain(thunder_dragon);
  p.pick(thunder_dragon, 0, LOCATION_DECK);
  p.summon(bazoo);
  bool idle_offers = false;
  p.check([&](const Event& e) { idle_offers = Play::listed(e.idle[5], thunder_dragon); });
  p.start();
  setup(p.moved(bazoo, LOCATION_MZONE, LOCATION_HAND), "Bazoo was not summoned");
  observed("Offered in the Summon window " + yn(p.offered(thunder_dragon, 0)) + ", usable from idle afterwards " + yn(idle_offers) + ";" + p.chain_text());
  setup(p.link_index(thunder_dragon) == 0 || idle_offers, "Thunder Dragon must be activatable at all in this fixture");
  if (historical) expect_rule(p.link_index(thunder_dragon) == 0, "Rule 6: priority is not limited to effects on the field, so a hand Ignition Effect can be Chain Link 1");
}
inline void garden_strips_gy_priority(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.field(black_garden, 1);
  p.hand(bazoo, 0);
  p.grave(plaguespreader, 0);
  p.hand(jerry_beans, 0);
  p.summon(bazoo);
  p.start();
  setup(p.activated(black_garden), "Black Garden did not trigger");
  observed("Plaguespreader offered during the trigger Chain " + yn(p.offered(plaguespreader, 0)) + ";" + p.chain_text());
  expect_rule(p.links.at(0).code == black_garden, "Rule 6: Black Garden's trigger starts the Chain");
  expect_rule(!p.offered(plaguespreader, 0), "Rule 6: no Ignition Effect when the Summon starts a Chain");
}
inline void spell_ignition_not_priority(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.hand(bazoo, 0);
  p.hand(flame_viper, 0);
  p.add(blaze_accelerator, 0, LOCATION_SZONE, 0, POS_FACEUP_ATTACK);
  p.monster(blue_eyes, 1);
  p.summon(bazoo);
  bool idle_offers = false;
  p.check([&](const Event& e) { idle_offers = Play::listed(e.idle[5], blaze_accelerator); });
  p.start();
  setup(p.moved(bazoo, LOCATION_MZONE, LOCATION_HAND), "Bazoo was not summoned");
  setup(idle_offers, "Blaze Accelerator must be activatable at all in this fixture");
  observed("Blaze Accelerator offered in the Summon window " + yn(p.offered(blaze_accelerator, 0)) + ", usable from idle afterwards " + yn(idle_offers));
  expect_rule(!p.offered(blaze_accelerator, 0), "A Spell's Ignition-like effect stays out of the Summon window, as before the Graveyard fix");
}
inline void book_resets_once_per_turn(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(dark_end, 0);
  p.monster(blue_eyes, 1, 0);
  p.monster(bazoo, 1, 1);
  p.hand(book_moon, 0);
  p.activate(dark_end).pick(blue_eyes);
  p.activate(book_moon).pick(dark_end);
  p.reposition(dark_end);
  bool offered = false;
  p.check([&](const Event& e) { offered = Play::listed(e.idle[5], dark_end); });
  p.start();
  setup(p.activated(book_moon), "Book of Moon did not activate");
  observed("Dark End effect offered again after Book and Flip Summon: " + yn(offered));
  expect_rule(offered, "Book of Moon ruling: a monster flipped face-down forgets if it used its once-per-turn effect");
}

// ---------------------------------------------------------------- 5xx: December 2026 card-rulings audit fixes
// Rulings: edisonformat.net card pages (Rulings.Edison / PSCT.Edison), fetched 2026-12-09, and the owner's
// rulings recorded in docs/edison-card-rulings-audit.md.
inline int atk_of(Play& p, int player, uint32_t code) {
  for (card* c : p.zone(player, LOCATION_MZONE))
    if (c->data.code == code) return int(p.d.query_value(player, LOCATION_MZONE, c->current.sequence, QUERY_ATTACK));
  return -1;
}
inline int draws_of(const Play& p, int player) {
  int n = 0;
  for (const auto& e : p.draws) if (e.player == player) n += e.count ? e.count : int(e.cards.size());
  return n;
}
// Royal Oppression: a Set copy can be flipped and its effect used at once, also in the negation window of a
// Special Summon that starts no Chain.
inline void oppression_set_summon(ConfAssets& a, int rule, bool trace, bool synchro) {
  Play p(a, rule, trace);
  p.monster(bazoo, 0);
  p.backrow(oppression, 0);
  const uint32_t summoned = synchro ? stardust : cyber_dragon;
  if (synchro) { p.monster(junk_synchron, 1, 0); p.monster(warwolf, 1, 1); p.monster(treeborn, 1, 2); p.extra(stardust, 1); }
  else p.hand(cyber_dragon, 1);
  p.end();
  p.spsummon(summoned);
  p.chain_when(oppression, [&p] { return p.seen(MSG_SPSUMMONING) && !p.seen(MSG_SPSUMMONED); });
  p.check(noop);
  p.start();
  observed("Oppression activated " + yn(p.activated(oppression)) + ", summoned monster on field " + yn(p.zone_has(1, LOCATION_MZONE, summoned)) +
           ", P0 LP " + std::to_string(p.d.lp(0)) + ";" + p.chain_text());
  expect_rule(p.activated(oppression), "Oppression ruling: a Set copy can be activated and its effect used against a Summon that starts no Chain");
  expect_rule(!p.zone_has(1, LOCATION_MZONE, summoned) && p.zone_has(1, LOCATION_GRAVE, summoned), "The Summon is negated and the monster destroyed");
  expect_rule(p.d.lp(0) == 7200, "800 Life Points are paid");
}
inline void oppression_set_effect(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.backrow(oppression, 0);
  p.backrow(call_haunted, 1);
  p.grave(bazoo, 1);
  p.end();
  p.activate(call_haunted).pick(bazoo);
  p.chain_when(oppression, [&p] { return p.activated(call_haunted); });
  p.accept(oppression);
  p.check(noop);
  p.start();
  setup(p.activated(call_haunted), "Call of the Haunted did not activate");
  observed("Oppression activated " + yn(p.activated(oppression)) + ", Bazoo on field " + yn(p.zone_has(1, LOCATION_MZONE, bazoo)) + ", P0 LP " + std::to_string(p.d.lp(0)));
  expect_rule(p.activated(oppression) && !p.zone_has(1, LOCATION_MZONE, bazoo) && p.d.lp(0) == 7200,
              "Oppression ruling: flipped in response to an effect that Special Summons, its effect is used at once");
}
inline void oppression_flipped_unused(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.backrow(oppression, 0);
  p.backrow(call_haunted, 1, 0);
  p.backrow(call_haunted, 1, 1);
  p.grave(bazoo, 1);
  p.grave(sangan, 1);
  p.end();
  p.activate(call_haunted).pick(bazoo);
  p.chain_when(oppression, [&p] { return p.activated(call_haunted); });
  p.chain_when(call_haunted, [&p] { return p.activated(oppression); });
  bool reoffered = false;
  p.hook = [&p, &reoffered](const Event& e) {
    if (e.kind == MSG_SELECT_CHAIN && p.chain_depth >= 3 && Play::listed(e.cards, oppression)) reoffered = true;
    return false;
  };
  p.check(noop);
  p.start();
  int calls = 0;
  for (const auto& l : p.links) if (l.code == call_haunted) ++calls;
  setup(p.activated(oppression) && calls == 2, "Chain Call, Oppression (flip only), Call did not form;" + p.chain_text());
  observed("Oppression's effect offered after the second Call: " + yn(reoffered) + ";" + p.chain_text());
  expect_rule(!reoffered, "Oppression ruling: flipped without using it, its effect cannot be used until it has resolved");
}
// Future Fusion against Royal Oppression, Koa'ki Meiru Drago and Cyber Phoenix.
inline void ff_oppression(ConfAssets& a, int rule, bool trace, bool standby) {
  Play p(a, rule, trace);
  p.hand(future_fusion, 0);
  p.extra(cyber_twin, 0);
  p.deck(cyber_dragon, 0);
  p.deck(cyber_dragon, 0);
  p.faceup_st(oppression, 1);
  p.activate(future_fusion);
  if (standby) {
    p.end(); p.end(); p.end(); p.end();
  } else {
    p.chain(oppression);
  }
  p.check(noop);
  p.start();
  setup(p.activated(future_fusion), "Future Fusion did not activate");
  if (!standby) {
    observed("Oppression offered against the activation " + yn(p.offered(oppression)) + ";" + p.chain_text() + "; Deck " + std::to_string(p.zone_count(0, LOCATION_DECK)));
    expect_rule(p.activated(oppression), "Future Fusion ruling: Royal Oppression can be chained to its activation");
    expect_rule(p.zone_count(0, LOCATION_DECK) == 2, "Negated, Future Fusion sends no materials");
    return;
  }
  bool standby_offer = std::any_of(p.offers.begin(), p.offers.end(), [](const Offer& o) { return o.code == oppression && o.phase == PHASE_STANDBY; });
  setup(p.zone_has(0, LOCATION_MZONE, cyber_twin), "Cyber Twin Dragon was not Fusion Summoned in the Standby Phase");
  observed("Oppression offered against the Standby Phase Fusion Summon " + yn(standby_offer));
  expect_rule(!standby_offer, "Future Fusion ruling: Royal Oppression cannot be chained when the monster is Fusion Summoned");
}
inline void ff_drago(ConfAssets& a, int rule, bool trace, bool wind_option) {
  Play p(a, rule, trace);
  p.monster(drago, 1);
  p.hand(future_fusion, 0);
  p.extra(cyber_twin, 0);
  p.deck(cyber_dragon, 0);
  p.deck(cyber_dragon, 0);
  if (wind_option) {
    p.extra(flame_wingman, 0);
    p.deck(avian, 0);
    p.deck(burstinatrix, 0);
    p.activate(future_fusion).pick(cyber_twin);
    p.check(noop);
    p.start();
    setup(p.activated(future_fusion), "Future Fusion did not activate");
    int cyber_in_deck = 0;
    for (card* c : p.zone(0, LOCATION_DECK)) if (c->data.code == cyber_dragon) ++cyber_in_deck;
    observed("Cyber Dragons left in the Deck " + std::to_string(cyber_in_deck) + ", Avian in GY " + yn(p.zone_has(0, LOCATION_GRAVE, avian)));
    expect_rule(cyber_in_deck == 2 && p.zone_has(0, LOCATION_GRAVE, avian),
                "Drago ruling: only a non-LIGHT/DARK Fusion Monster can be revealed (Flame Wingman, not Cyber Twin Dragon)");
    return;
  }
  bool offered = true;
  p.check([&](const Event& e) { offered = Play::listed(e.idle[5], future_fusion); });
  p.start();
  observed("Future Fusion offered with only a LIGHT Fusion Monster in the Extra Deck: " + yn(offered));
  expect_rule(!offered, "Drago ruling: Future Fusion cannot be activated unless a non-LIGHT/DARK monster is revealed");
}
inline void ff_overdragon_phoenix(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(cyber_phoenix, 0);
  p.hand(future_fusion, 0);
  p.extra(overdragon, 0);
  p.deck(cyber_dragon, 0);
  p.deck(mechanicalchaser, 0);
  p.activate(future_fusion);
  p.end(); p.end(); p.end(); p.end();
  p.check(noop);
  p.start();
  setup(p.zone_has(0, LOCATION_GRAVE, cyber_phoenix) && p.zone_has(0, LOCATION_GRAVE, future_fusion),
        "Overdragon was not Summoned or did not send Phoenix and Future Fusion to the Graveyard");
  observed("Overdragon on field " + yn(p.zone_has(0, LOCATION_MZONE, overdragon)));
  expect_rule(p.zone_has(0, LOCATION_MZONE, overdragon),
              "Overdragon ruling: Future Fusion is still negated by Cyber Phoenix as both leave, so Overdragon stays");
}
// Deck Devastation Virus: a "?" ATK monster counts as 0 ATK in the hand or face-down.
inline void ddv_question_atk(ConfAssets& a, int rule, bool trace, int where) {
  Play p(a, rule, trace, 0, where == 1 ? 1 : 0);
  p.monster(dark_armed, 1);
  p.backrow(ddv, 1);
  if (where == 0) { p.hand(tragoedia, 0); p.hand(mystical_elf, 0); }
  if (where == 1) { p.deck(tragoedia, 0); p.deck(tragoedia, 0); p.deck(bazoo, 1); p.deck(bazoo, 1); }
  if (where == 2) { p.set_monster(tragoedia, 0); for (int i = 0; i < 3; ++i) p.hand(blue_eyes, 0); }
  p.end();
  p.activate(ddv).pick(dark_armed);
  if (where == 1) p.end();
  p.check(noop);
  p.start();
  setup(p.activated(ddv), "Deck Devastation Virus did not activate");
  int in_grave = 0;
  for (card* c : p.zone(0, LOCATION_GRAVE)) if (c->data.code == tragoedia) ++in_grave;
  observed("Tragoedias destroyed " + std::to_string(in_grave) + ", Mystical Elf destroyed " + yn(p.zone_has(0, LOCATION_GRAVE, mystical_elf)));
  if (where == 0) setup(p.zone_has(0, LOCATION_GRAVE, mystical_elf), "The Virus did not resolve");
  expect_rule(in_grave == (where == 1 ? 2 : 1), "Virus ruling: a \"?\" ATK monster in the hand or face-down counts as 0 ATK and is destroyed");
}
inline void prison_chained(ConfAssets& a, int rule, bool trace, bool negate_attack) {
  Play p(a, rule, trace);
  const uint32_t response = negate_attack ? negate_attack_card : fiendish_chain;
  p.monster(cyber_dragon, 1);
  p.monster(jerry_beans, 0);
  p.backrow(dimensional_prison, 0, 0);
  p.backrow(response, 0, 1);
  p.chain_when(dimensional_prison, [&p] { return p.seen(MSG_ATTACK); });
  p.chain_when(response, [&p] { return p.activated(dimensional_prison); });
  p.pick(cyber_dragon).pick(cyber_dragon);
  p.end();
  p.battle();
  p.attack(cyber_dragon, jerry_beans);
  p.check(noop);
  p.start();
  setup(p.activated(dimensional_prison) && p.activated(response), "Chain did not form");
  observed("Cyber Dragon banished " + yn(p.zone_has(1, LOCATION_REMOVED, cyber_dragon)) + ", on field " + yn(p.zone_has(1, LOCATION_MZONE, cyber_dragon)) + ";" + p.chain_text());
  if (negate_attack) expect_rule(p.zone_has(1, LOCATION_MZONE, cyber_dragon), "Dimensional Prison ruling: the attack negated, the monster is not banished");
  else expect_rule(p.zone_has(1, LOCATION_REMOVED, cyber_dragon), "Dimensional Prison ruling: Fiendish Chain chained, the attacker is still banished");
}
// Shrink: half the printed ATK until the End Phase; a monster whose ATK is set by its own effect goes to 0.
inline void shrink_case(ConfAssets& a, int rule, bool trace, int which) {
  Play p(a, rule, trace);
  int after = -1, later = -1;
  uint32_t target = 0;
  int owner = 0;
  if (which == 0) {
    target = chimeratech;
    p.monster(cyber_dragon, 0, 0); p.monster(cyber_dragon, 0, 1); p.extra(chimeratech, 0); p.hand(shrink, 0);
    p.spsummon(chimeratech);
    p.activate(shrink).pick(chimeratech);
  } else if (which == 1) {
    target = luster_dragon; owner = 1;
    p.monster(luster_dragon, 1); p.hand(shrink, 0); p.hand(shrink, 0);
    p.activate(shrink).pick(luster_dragon);
    p.activate(shrink).pick(luster_dragon);
  } else if (which == 2) {
    target = overdragon;
    p.monster(cyber_dragon, 0, 0); p.monster(mechanicalchaser, 0, 1); p.extra(overdragon, 0);
    p.hand(polymerization, 0); p.hand(shrink, 0);
    p.activate(polymerization).pick(overdragon);
    p.activate(shrink).pick(overdragon);
  } else {
    target = tragoedia;
    p.monster(tragoedia, 0); p.hand(shrink, 0); p.hand(blue_eyes, 0); p.hand(blue_eyes, 0);
    p.activate(shrink).pick(tragoedia);
  }
  p.check([&](const Event&) { after = atk_of(p, owner, target); });
  if (which == 0) { p.end(); p.end(); p.check([&](const Event&) { later = atk_of(p, owner, target); }); }
  p.start();
  setup(p.activated(shrink) && after >= 0, "Shrink did not resolve on the target");
  observed("ATK after Shrink " + std::to_string(after) + (which == 0 ? ", on the next own turn " + std::to_string(later) : ""));
  if (which == 0) expect_rule(after == 0 && later == 0, "Shrink ruling: Chimeratech Fortress Dragon's ATK becomes 0 at once and stays 0");
  if (which == 1) expect_rule(after == 950, "Shrink ruling: a second Shrink does not halve again");
  if (which == 2) expect_rule(after == 0, "Owner's ruling: a monster whose ATK is set by its own effect goes to 0");
  if (which == 3) expect_rule(after == 1200, "Shrink ruling: Tragoedia keeps its gain (0 halved, then 600 per card in hand)");
}
// Shrink on Gladiator Beast Laquari Summoned by a Gladiator Beast (original ATK 2100 by its own effect).
// point 0: while Shrink applies; 1: after the End Phase; 2: after leaving and a new Summon by a Gladiator Beast.
inline void shrink_laquari(ConfAssets& a, int rule, bool trace, int point) {
  Play p(a, rule, trace);
  p.monster(gb_laquari, 0);
  p.hand(test_tiger, 0);
  p.hand(test_tiger, 0);
  p.hand(shrink, 0);
  p.deck(gb_darius, 0);  // Test Tiger needs a Gladiator Beast in the Deck when it is activated
  int before = -1, after = -1, next_turn = -1, resummoned = -1;
  p.spsummon(test_tiger);
  p.activate(test_tiger).pick(gb_laquari, 0, LOCATION_MZONE).pick(gb_laquari, 0, LOCATION_DECK);
  p.check([&](const Event&) { before = atk_of(p, 0, gb_laquari); });
  p.activate(shrink).pick(gb_laquari);
  p.check([&](const Event&) { after = atk_of(p, 0, gb_laquari); });
  p.end();
  p.check([&](const Event&) { next_turn = atk_of(p, 0, gb_laquari); });
  p.end();
  p.spsummon(test_tiger);
  p.activate(test_tiger).pick(gb_laquari, 0, LOCATION_MZONE).pick(gb_laquari, 0, LOCATION_DECK);
  p.check([&](const Event&) { resummoned = atk_of(p, 0, gb_laquari); });
  p.start();
  setup(before == 2100, "Laquari was not Special Summoned by Test Tiger with 2100 ATK (" + std::to_string(before) + ")");
  setup(p.activated(shrink) && resummoned >= 0, "Shrink did not resolve or Laquari was not Summoned again");
  observed("Laquari ATK: Summoned by Test Tiger " + std::to_string(before) + ", after Shrink " + std::to_string(after) +
           ", after the End Phase " + std::to_string(next_turn) + ", Summoned again by Test Tiger " + std::to_string(resummoned));
  if (point == 0) expect_rule(after == 900, "Owner's ruling and the Edison text: half the printed ATK, 1800, is 900 though Laquari is 2100");
  if (point == 1) expect_rule(next_turn == 2100, "Shrink ends in the End Phase; Laquari's own effect gives 2100 again");
  if (point == 2) expect_rule(resummoned == 2100, "Summoned again by a Gladiator Beast, Laquari has 2100 ATK");
}
inline void stratos_destroy(ConfAssets& a, int rule, bool trace, bool stardust_case) {
  Play p(a, rule, trace);
  p.monster(prisma, 0);
  p.hand(stratos, 0);
  p.backrow(waboku, 1);
  if (stardust_case) p.monster(stardust, 1);
  p.accept(stratos);
  p.summon(stratos);
  p.check(noop);
  p.start();
  setup(p.activated(stratos), "Stratos did not activate");
  observed("Stardust offered " + yn(p.offered(stardust, 1)) + ", Waboku on field after declining to destroy " + yn(p.zone_has(1, LOCATION_SZONE, waboku)));
  if (stardust_case) expect_rule(!p.offered(stardust, 1), "Stratos ruling: Stardust Dragon cannot negate the destroy effect");
  else expect_rule(p.zone_has(1, LOCATION_SZONE, waboku), "Stratos ruling: zero cards may be destroyed");
}
inline void armory_field_atk(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(armory_arm, 0, 0);
  p.monster(warwolf, 0, 1);
  p.monster(tragoedia, 1);
  for (int i = 0; i < 3; ++i) p.hand(blue_eyes, 1);
  p.end(); p.end();
  p.activate(armory_arm).pick(warwolf);
  p.battle();
  p.attack(warwolf, tragoedia);
  p.check(noop);
  p.start();
  setup(p.zone_has(1, LOCATION_GRAVE, tragoedia), "Tragoedia was not destroyed by battle");
  observed("P1 LP " + std::to_string(p.d.lp(1)) + " (3000 attacker against 1800 Tragoedia)");
  expect_rule(p.d.lp(1) == 8000 - 1200 - 1800, "Armory Arm ruling: damage equals the destroyed monster's ATK on the field (Tragoedia 1800)");
}
inline void afd_case(ConfAssets& a, int rule, bool trace, bool resummon) {
  Play p(a, rule, trace);
  if (resummon) {
    p.monster(ancient_fairy, 0, 0);
    p.monster(junk_synchron, 0, 1);
    p.monster(warwolf, 0, 2);
    p.field(necrovalley, 0);
    p.hand(gaia_power, 0);
    p.backrow(compulsory, 0);
    p.extra(stardust, 1);
    p.activate(ancient_fairy);
    p.activate(compulsory).pick(ancient_fairy);
    p.spsummon(ancient_fairy).pick(junk_synchron).pick(warwolf);
    p.activate(gaia_power);
    bool offered = false;
    p.check([&](const Event& e) { offered = Play::listed(e.idle[5], ancient_fairy); });
    p.start();
    setup(p.zone_has(0, LOCATION_GRAVE, necrovalley) && p.zone_has(0, LOCATION_MZONE, ancient_fairy) && p.zone_has(0, LOCATION_SZONE, gaia_power),
          "AFD did not destroy, return, come back and see a new Field Spell");
    observed("AFD's effect offered again after leaving and being Synchro Summoned again: " + yn(offered));
    expect_rule(offered, "Owner's ruling: AFD's effects are once per turn per copy on the field, not hard once per turn");
    return;
  }
  p.monster(ancient_fairy, 0);
  p.field(gaia_power, 0);
  p.deck(gaia_power, 0);
  p.yesno_answers.push_back(1);
  p.activate(ancient_fairy);
  p.check(noop);
  p.start();
  setup(p.activated(ancient_fairy) && p.d.lp(0) == 9000, "AFD did not destroy the Field Spell");
  observed("Gaia Power from the Deck in hand " + yn(p.zone_has(0, LOCATION_HAND, gaia_power)));
  expect_rule(p.zone_has(0, LOCATION_HAND, gaia_power), "Edison text: any Field Spell can be added, even one with the destroyed card's name");
}
inline void flip_flop_own(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.set_monster(flip_flop, 0, 0);
  p.monster(bazoo, 0, 1);
  p.accept(flip_flop);
  p.reposition(flip_flop);
  p.pick(bazoo);
  p.check(noop);
  p.start();
  observed("Flip Flop Frog activated " + yn(p.activated(flip_flop)) + ", Bazoo in hand " + yn(p.zone_has(0, LOCATION_HAND, bazoo)));
  expect_rule(p.zone_has(0, LOCATION_HAND, bazoo), "Owner's ruling: Flip Flop Frog can return its controller's own monsters");
}
inline void charge_deck_size(ConfAssets& a, int rule, bool trace, int cards) {
  Play p(a, rule, trace);
  p.hand(charge_lb, 0);
  p.deck(lyla, 0);
  for (int i = 1; i < cards; ++i) p.deck(bazoo, 0);
  bool offered = false;
  p.check([&](const Event& e) { offered = Play::listed(e.idle[5], charge_lb); });
  p.start();
  observed("Charge offered with " + std::to_string(cards) + " cards in the Deck: " + yn(offered));
  expect_rule(offered == (cards >= 4), "Charge ruling: it cannot be activated unless there are at least 4 cards in the Deck");
}
inline void hamster_case(ConfAssets& a, int rule, bool trace, bool beast, bool answer_yes = true) {
  Play p(a, rule, trace);
  p.set_monster(mega_hamster, 0);
  if (beast) { p.deck(nimble_momonga, 0); p.accept(mega_hamster); p.yesno_answers.push_back(answer_yes ? 1 : 0); }
  p.reposition(mega_hamster);
  p.check(noop);
  p.start();
  observed("Hamster activated " + yn(p.activated(mega_hamster)) + ", Momonga Set " + yn(p.zone_has(0, LOCATION_MZONE, nimble_momonga)) +
           ", Momonga in Deck " + yn(p.zone_has(0, LOCATION_DECK, nimble_momonga)));
  expect_rule(p.activated(mega_hamster), "Hamster ruling: the Flip Effect is mandatory and activates with no Beast in the Deck");
  if (beast && answer_yes) expect_rule(p.zone_has(0, LOCATION_MZONE, nimble_momonga), "Chosen at resolution, the Beast is Special Summoned");
  if (beast && !answer_yes)
    expect_rule(!p.zone_has(0, LOCATION_MZONE, nimble_momonga) && p.zone_has(0, LOCATION_DECK, nimble_momonga),
                "Hamster ruling: answering no at resolution, the effect has activated and nothing is Summoned");
}
inline void soul_exchange_facedown(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(luster_dragon, 1);
  p.hand(soul_exchange, 0);
  p.hand(book_moon, 0);
  p.hand(frostosaurus, 0);
  p.activate(soul_exchange).pick(luster_dragon);
  p.activate(book_moon).pick(luster_dragon);
  bool offered = false;
  p.check([&](const Event& e) { offered = Play::listed(e.idle[0], frostosaurus) || Play::listed(e.idle[3], frostosaurus); });
  p.start();
  setup(p.activated(book_moon) && p.d.position(1, LOCATION_MZONE, 0) == POS_FACEDOWN_DEFENSE, "Luster Dragon was not flipped face-down");
  observed("Tribute Summon of Frostosaurus offered with the face-down target: " + yn(offered));
  expect_rule(offered, "Soul Exchange ruling: the target can still be Tributed after it is flipped face-down");
}
inline void rejuvenation_case(ConfAssets& a, int rule, bool trace, bool soul) {
  Play p(a, rule, trace);
  for (int i = 0; i < 4; ++i) p.deck(bazoo, 0);
  p.hand(super_rejuvenation, 0);
  if (soul) {
    p.monster(luster_dragon, 1);
    p.hand(soul_exchange, 0);
    p.hand(frostosaurus, 0);
    p.activate(soul_exchange).pick(luster_dragon);
    p.summon(frostosaurus).pick(luster_dragon);
    p.activate(super_rejuvenation);
  } else {
    p.hand(card_destruction, 0);
    p.hand(luster_dragon, 0);
    p.hand(bazoo, 0);
    p.activate(super_rejuvenation);
    p.activate(card_destruction);
  }
  p.end();
  p.stop_at_turn = 2;
  p.start();
  setup(p.activated(super_rejuvenation), "Super Rejuvenation did not activate");
  if (soul) setup(p.zone_has(0, LOCATION_MZONE, frostosaurus) && p.zone_has(1, LOCATION_GRAVE, luster_dragon), "Luster Dragon was not Tributed");
  observed("P0 cards drawn " + std::to_string(draws_of(p, 0)));
  if (soul) expect_rule(draws_of(p, 0) == 1, "Super Rejuvenation ruling: the opponent's Dragon Tributed by Soul Exchange counts");
  else expect_rule(draws_of(p, 0) == 3, "Super Rejuvenation ruling: a discarded Dragon counts, a non-Dragon does not (2 for Card Destruction + 1)");
}
inline void offering_chain(ConfAssets& a, int rule, bool trace, bool set) {
  Play p(a, rule, trace);
  if (set) { p.backrow(offering, 0); p.hand(bazoo, 0); p.hand(sangan, 0); p.accept(offering); }
  else { p.faceup_st(offering, 0); p.hand(bazoo, 0); }
  bool chained = false;
  p.hook = [&p, &chained](const Event& e) {
    if (e.kind == MSG_SELECT_CHAIN && e.player == 0 && p.chain_depth >= 1 && Play::listed(e.cards, offering)) chained = true;
    return false;
  };
  p.activate(offering);
  p.check(noop);
  p.start();
  setup(p.activated(offering), "Ultimate Offering did not activate");
  observed("Offering's effect offered again in the same Chain: " + yn(chained) + "; LP " + std::to_string(p.d.lp(0)));
  if (!set) expect_rule(chained, "Offering ruling: its effect can be chained to itself with only 1 monster in hand");
  else expect_rule(!chained && p.d.lp(0) == 7500, "Offering ruling: flipped and used, it cannot be used again in that Chain");
}

// Follow-up tests to the December 2026 fixes.
// Royal Oppression's Summon-window activation (e2) answers only a Special Summon outside the Damage Step.
// kind 0: Gorz in the Damage Step; 1: a Normal Summon; 2: a Flip Summon. Solemn Judgment makes sure a
// negation window opens for the Normal and Flip Summon.
inline void oppression_refused(ConfAssets& a, int rule, bool trace, int kind) {
  Play p(a, rule, trace);
  if (kind == 0) {
    p.hand(gorz, 0);
    p.monster(blue_eyes, 1);
    p.backrow(oppression, 1, 0);
    p.chain(gorz).accept(gorz);
    p.end();
    p.battle();
    p.attack(blue_eyes);
    p.check(noop);
    p.start();
    setup(p.zone_has(0, LOCATION_MZONE, gorz), "Gorz was not Summoned");
    bool ds = false;
    for (const auto& o : p.offers)
      if ((o.phase == PHASE_DAMAGE || o.phase == PHASE_DAMAGE_CAL) && o.code == oppression) ds = true;
    observed("Set Oppression offered in the Damage Step " + yn(ds) + ", activated " + yn(p.activated(oppression)));
    expect_rule(!ds && !p.activated(oppression), "Gorz ruling and Oppression's card text: a Set Oppression cannot be used in the Damage Step");
    return;
  }
  const int opening = kind == 1 ? MSG_SUMMONING : MSG_FLIPSUMMONING;
  const int done = kind == 1 ? MSG_SUMMONED : MSG_FLIPSUMMONED;
  p.backrow(oppression, 0, 0);
  p.backrow(solemn, 0, 1);
  if (kind == 1) p.hand(bazoo, 1); else p.set_monster(bazoo, 1);
  bool window = false, offered = false;
  p.hook = [&](const Event& e) {
    if (e.kind == MSG_SELECT_CHAIN && e.player == 0 && p.seen(opening) && !p.seen(done)) {
      window = true;
      if (Play::listed(e.cards, oppression)) offered = true;
    }
    return false;
  };
  p.end();
  if (kind == 1) p.summon(bazoo); else p.reposition(bazoo);
  p.check(noop);
  p.start();
  setup(window, "No negation window was offered to P0 (Solemn Judgment)");
  observed("Oppression offered in the " + std::string(kind == 1 ? "Normal" : "Flip") + " Summon window " + yn(offered) +
           ", Bazoo on field " + yn(p.zone_has(1, LOCATION_MZONE, bazoo)) + ", P0 LP " + std::to_string(p.d.lp(0)));
  expect_rule(!offered && p.zone_has(1, LOCATION_MZONE, bazoo) && p.d.lp(0) == 8000,
              "Oppression's card text: only a Special Summon can be negated");
}
// Dimensional Prison: the attacker changes control in the Chain (Enemy Controller), so it is no longer
// the opponent's attacking monster and is not banished.
inline void prison_control(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(cyber_dragon, 1);
  p.monster(jerry_beans, 0, 0);
  p.monster(bazoo, 0, 1);
  p.backrow(dimensional_prison, 0, 0);
  p.backrow(enemy_controller, 0, 1);
  p.chain_when(dimensional_prison, [&p] { return p.seen(MSG_ATTACK); });
  p.chain_when(enemy_controller, [&p] { return p.activated(dimensional_prison); });
  p.option_answers.push_back(1);
  p.pick(cyber_dragon).pick(bazoo).pick(cyber_dragon);
  p.end();
  p.battle();
  p.attack(cyber_dragon, jerry_beans);
  p.check(noop);
  p.start();
  setup(p.activated(dimensional_prison) && p.activated(enemy_controller) && p.zone_has(0, LOCATION_GRAVE, bazoo),
        "Chain Prison, Enemy Controller (Tribute Bazoo) did not form;" + p.chain_text());
  observed("Cyber Dragon banished " + yn(p.zone_has(1, LOCATION_REMOVED, cyber_dragon)) + ", on P0's field " +
           yn(p.zone_has(0, LOCATION_MZONE, cyber_dragon)) + ";" + p.chain_text());
  expect_rule(!p.zone_has(1, LOCATION_REMOVED, cyber_dragon) && p.zone_has(0, LOCATION_MZONE, cyber_dragon),
              "Dimensional Prison ruling: no longer the opponent's attacking monster, it is not banished");
}
// Stratos with 2 other HEROes may destroy 1 of the 2 Spells and Traps.
inline void stratos_partial(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(prisma, 0, 0);
  p.monster(avian, 0, 1);
  p.hand(stratos, 0);
  p.backrow(waboku, 1, 0);
  p.backrow(waboku, 1, 1);
  p.accept(stratos);
  p.yesno_answers.push_back(1);
  p.summon(stratos);
  p.pick(waboku);
  p.check(noop);
  p.start();
  setup(p.activated(stratos), "Stratos did not activate");
  int grave = 0, field = 0;
  for (card* c : p.zone(1, LOCATION_GRAVE)) if (c->data.code == waboku) ++grave;
  for (card* c : p.zone(1, LOCATION_SZONE)) if (c->data.code == waboku) ++field;
  observed("Wabokus destroyed " + std::to_string(grave) + ", left on field " + std::to_string(field));
  expect_rule(grave == 1 && field == 1, "Stratos text: up to the number of other HEROes, so 1 of 2 may be destroyed");
}
// Ancient Fairy Dragon flipped face-down and face-up again is a new card: its once-per-turn effect can be
// used again that turn.
inline void afd_flip(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(ancient_fairy, 0);
  p.field(gaia_power, 0);
  p.deck(necrovalley, 0);
  p.hand(book_moon, 0);
  p.yesno_answers.push_back(1);
  p.activate(ancient_fairy);
  p.activate(book_moon).pick(ancient_fairy);
  p.reposition(ancient_fairy);
  p.activate(necrovalley);
  bool offered = false;
  p.check([&](const Event& e) { offered = Play::listed(e.idle[5], ancient_fairy); });
  p.start();
  setup(p.activated(ancient_fairy) && p.activated(book_moon) && p.zone_has(0, LOCATION_SZONE, necrovalley) &&
        p.d.position(0, LOCATION_MZONE, 0) == POS_FACEUP_ATTACK,
        "AFD did not destroy and search, or was not flipped face-down and Flip Summoned, or Necrovalley not activated");
  observed("AFD's effect offered again after it was flipped face-down and face-up: " + yn(offered));
  expect_rule(offered, "Once per turn (Edison text) counts per copy on the field; flipped face-down, it is a new card");
}
// Icarus Attack cannot Tribute the opponent's face-down Winged Beast that is Soul Exchange's target
// (Soul Exchange lets it be Tributed for a Tribute Summon only); an own face-down Winged Beast can be.
inline void icarus_soul(ConfAssets& a, int rule, bool trace, bool own) {
  Play p(a, rule, trace);
  p.backrow(icarus_attack, 0);
  p.backrow(waboku, 1);
  if (own) {
    p.set_monster(sirocco, 0);
    p.monster(bazoo, 1);
  } else {
    p.monster(sirocco, 1);
    p.hand(soul_exchange, 0);
    p.hand(book_moon, 0);
    p.activate(soul_exchange).pick(sirocco);
    p.activate(book_moon).pick(sirocco);
  }
  bool offered = false;
  p.check([&](const Event& e) { offered = Play::listed(e.idle[5], icarus_attack); });
  p.start();
  if (!own) setup(p.activated(book_moon) && p.d.position(1, LOCATION_MZONE, 0) == POS_FACEDOWN_DEFENSE, "Sirocco was not flipped face-down");
  observed("Icarus Attack offered: " + yn(offered));
  if (own) expect_rule(offered, "Icarus Attack ruling: an own face-down Winged Beast can be Tributed");
  else expect_rule(!offered, "Soul Exchange's target can be Tributed for a Tribute Summon only, not for Icarus Attack");
}

// ---------------------------------------------------------------- 55x: card rulings audit, group B
// Gladiator Beast tag-out at the end of the Battle Phase, with or without Skill Drain face-up.
// P1 attacks with the Gladiator Beast in turn 2 and is offered the tag-out once the Battle Phase ends.
inline void gb_tagout_drain(ConfAssets& a, int rule, bool trace, uint32_t gb, uint32_t partner, bool drain) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0, POS_FACEUP_DEFENSE);
  p.monster(gb, 1);
  if (drain) p.faceup_st(skill_drain, 1);
  p.deck(partner, 1);
  p.end();
  p.battle();
  p.attack(gb, jerry_beans);
  p.end_battle();
  // A lone optional trigger is offered as a yes/no prompt, not a chain prompt.
  p.accept(gb);
  p.pick(partner);
  p.start();
  setup(!p.battles.empty(), "The Gladiator Beast did not battle");
  observed("Tag-out offered " + yn(p.offered(gb, 1)) + ", activated " + yn(p.activated(gb)) + ", partner on field " +
           yn(p.zone_has(1, LOCATION_MZONE, partner)) + ", Gladiator Beast in Deck " + yn(p.zone_has(1, LOCATION_DECK, gb)) +
           ", negated links " + std::to_string(p.disabled.size() + p.negated.size()) + ";" + p.chain_text());
  expect_rule(p.activated(gb), "Gladiator Beast ruling: the tag-out can be activated while Skill Drain applies");
  expect_rule(p.zone_has(1, LOCATION_MZONE, partner) && p.zone_has(1, LOCATION_DECK, gb),
              "Gladiator Beast ruling: the tag-out resolves while Skill Drain applies, without being negated");
}

inline constexpr uint32_t gb_secutor = 77642288, gb_samnite = 2619149, gb_heraklinos = 27346636, gb_equeste = 57731460,
  kristya = 59509952, infernal_prodigy = 50304345, burial_dd = 48976825, beckoning_light = 16255442;
inline card* find_card(const Play& p, int player, int location, uint32_t code) {
  for (card* c : p.zone(player, location)) if (c->data.code == code) return c;
  return nullptr;
}
inline bool is_negated(card* c) { return c && c->is_status(STATUS_DISABLED); }
inline int base_atk(Play& p, int player, uint32_t code) {
  card* c = find_card(p, player, LOCATION_MZONE, code);
  return c ? c->get_base_attack() : -1;
}
// Turn 1 passes; in turn 2 P1's Bestiari battles a Jerry Beans Man in Defense Position and tags out into `into`.
// The opponent keeps a second Jerry Beans Man for a later battle.
inline void gb_tag_in(Play& p, uint32_t into) {
  p.monster(jerry_beans, 0, 0, POS_FACEUP_DEFENSE);
  p.monster(jerry_beans, 0, 1, POS_FACEUP_DEFENSE);
  p.monster(gb_bestiari, 1, 0);
  p.deck(into, 1);
  p.end();
  p.battle();
  p.attack(gb_bestiari, jerry_beans);
  p.end_battle();
  p.accept(gb_bestiari);
  p.pick(into);
}

// Darius revives Laquari. mode 0: nothing responds and Darius stays; 1: Book of Moon on Darius in response
// to its effect; 2: Compulsory Evacuation Device on Darius in response; 3: Darius flipped by Book of Moon
// in the next turn; 4: Bottomless Trap Hole banishes Darius in response; 5: Compulsory Evacuation Device
// returns Darius in the next turn, so the revived monster is shuffled into the Deck; 6: Ring of Destruction
// destroys Darius in response while Macro Cosmos (outside the known pool) is face-up, so it is destroyed and
// banished, but not by Bottomless Trap Hole.
inline void darius_case(ConfAssets& a, int rule, bool trace, int mode) {
  Play p(a, rule, trace);
  gb_tag_in(p, gb_darius);
  p.grave(gb_laquari, 1);
  p.accept(gb_darius);
  p.pick(gb_laquari);
  const uint32_t response = mode == 1 ? book_moon : mode == 2 ? compulsory : mode == 4 ? bottomless : mode == 6 ? ring_destruction : 0;
  if (mode == 6) p.faceup_st(macro_cosmos, 0, 1);
  if (response) {
    p.backrow(response, 0, 0);
    p.chain_when(response, [&p] { return p.activated(gb_darius); });
    if (response != bottomless) p.pick(gb_darius);
  }
  if (mode == 3) {
    p.hand(book_moon, 0);
    p.activate(book_moon).pick(gb_darius);
  }
  if (mode == 5) {
    p.backrow(compulsory, 0, 0);
    p.chain_when(compulsory, [&p] { return p.turn >= 3; }).pick(gb_darius);
    p.check(noop);
  }
  p.start();
  setup(p.activated(gb_darius), "Darius's effect was not activated");
  if (response) setup(p.activated(response), "The response was not activated");
  if (mode == 3) setup(p.activated(book_moon), "Book of Moon was not activated");
  if (mode == 5) {
    setup(p.activated(compulsory) && p.zone_has(1, LOCATION_HAND, gb_darius), "Darius was not returned to the hand");
    observed("Laquari shuffled into the Deck " + yn(p.zone_has(1, LOCATION_DECK, gb_laquari)) + ";" + p.chain_text());
    expect_rule(p.zone_has(1, LOCATION_DECK, gb_laquari), "Darius: if it leaves the field, its target is shuffled into the Deck");
    return;
  }
  card* laquari = find_card(p, 1, LOCATION_MZONE, gb_laquari);
  setup(laquari != nullptr, "Laquari was not revived");
  card* darius = find_card(p, 1, LOCATION_MZONE, gb_darius);
  observed("Darius on the field " + yn(darius != nullptr) + (darius ? (darius->is_position(POS_FACEUP) ? " face-up" : " face-down") : "") +
           "; Laquari negated " + yn(is_negated(laquari)) + ", base ATK " + std::to_string(base_atk(p, 1, gb_laquari)) + ";" + p.chain_text());
  if (mode == 6) setup(p.zone_has(1, LOCATION_REMOVED, gb_darius), "Darius was not destroyed and banished");
  if (mode == 0 || mode == 4)
    expect_rule(is_negated(laquari), "Darius ruling: the revived monster's effects are negated while Darius is face-up (and, by the stated exception, after Bottomless Trap Hole)");
  else
    expect_rule(!is_negated(laquari), "Darius ruling: if Darius is not face-up on the field when its effect resolves, or is flipped face-down later, the revived monster is not negated");
}

// Secutor tagged in during turn 2 battles in turn 4. mode 0: Light and Darkness Dragon (Set in turn 1, flipped in
// turn 3) negates the activation; 1: one free Monster Zone; 2: no free Monster Zone; 3: Book of Moon on Secutor in
// turn 3, Flip Summoned in turn 4.
inline void secutor_case(ConfAssets& a, int rule, bool trace, int mode) {
  Play p(a, rule, trace);
  gb_tag_in(p, gb_secutor);
  p.deck(gb_laquari, 1);
  p.deck(gb_equeste, 1);
  const int fillers = mode == 1 ? 3 : mode == 2 ? 4 : 0;
  for (int i = 0; i < fillers; ++i) p.monster(blue_eyes, 1, 1 + i, POS_FACEUP_DEFENSE);
  if (mode == 0) { p.set_monster(light_dark_dragon, 0, 2); p.reposition(light_dark_dragon); }
  if (mode == 3) { p.hand(book_moon, 0); p.activate(book_moon).pick(gb_secutor); }
  p.end();
  if (mode == 3) p.reposition(gb_secutor);
  p.battle();
  p.attack(gb_secutor, jerry_beans);
  p.end_battle();
  p.start();
  int activations = 0;
  for (const auto& l : p.links) if (l.code == gb_secutor) ++activations;
  setup(p.zone_has(1, LOCATION_MZONE, gb_secutor), "Secutor was not on the field at the end");
  setup(p.battles.size() >= 2, "Secutor did not battle");
  if (mode == 0) setup(p.activated(light_dark_dragon), "Light and Darkness Dragon did not negate");
  int summoned = 0, destroyed = 0;
  for (uint32_t gb : {gb_laquari, gb_equeste, gb_bestiari}) {
    summoned += p.zone_has(1, LOCATION_MZONE, gb);
    destroyed += p.zone_has(1, LOCATION_GRAVE, gb);
  }
  observed("Secutor activations " + std::to_string(activations) + ", Gladiator Beasts Summoned " + std::to_string(summoned) +
           ", sent to the Graveyard " + std::to_string(destroyed) + ";" + p.chain_text());
  if (mode == 0) expect_rule(activations == 1, "Secutor ruling: once its activation is negated it does not activate again");
  if (mode == 1) expect_rule(activations == 1 && summoned == 1 && destroyed == 1, "Secutor ruling: with one free zone one is Summoned and the other is destroyed");
  if (mode == 2) expect_rule(activations == 1 && summoned == 0 && destroyed == 2, "Secutor ruling: with no free zone both are destroyed");
  if (mode == 3) expect_rule(activations == 0, "Secutor ruling: flipped face-down, it is no longer Summoned by a Gladiator Beast");
}

// Samnite tagged in during turn 2; in turn 3 the opponent uses Forbidden Chalice (mode 0) or Book of Moon (mode 1)
// on it; in turn 4 it (Flip Summoned in mode 1) destroys a Jerry Beans Man by battle.
inline void samnite_case(ConfAssets& a, int rule, bool trace, int mode) {
  Play p(a, rule, trace);
  gb_tag_in(p, gb_samnite);
  p.deck(gb_laquari, 1);
  p.accept(gb_samnite);
  p.pick(gb_laquari);
  const uint32_t spell = mode == 0 ? chalice : book_moon;
  p.hand(spell, 0);
  p.activate(spell).pick(gb_samnite);
  p.end();
  if (mode == 1) p.reposition(gb_samnite);
  p.battle();
  p.attack(gb_samnite, jerry_beans);
  p.check(noop);
  p.start();
  setup(p.activated(spell), "The opponent's Spell was not activated");
  setup(p.zone_has(0, LOCATION_GRAVE, jerry_beans) && p.battles.size() >= 2, "Samnite did not destroy a monster in turn 4");
  observed("Search offered " + yn(p.offered(gb_samnite, 1)) + ", Laquari in hand " + yn(p.zone_has(1, LOCATION_HAND, gb_laquari)) + ";" + p.chain_text());
  if (mode == 0) expect_rule(p.zone_has(1, LOCATION_HAND, gb_laquari), "Samnite ruling: a negation that ended does not take away its Summon by a Gladiator Beast");
  else expect_rule(!p.offered(gb_samnite, 1), "Samnite ruling: flipped face-down, it is no longer Summoned by a Gladiator Beast");
}

// Laquari tagged in during turn 2, Forbidden Chalice on it in turn 3; its original ATK in turn 4.
inline void laquari_chalice(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  gb_tag_in(p, gb_laquari);
  int before = -1, after = -1;
  p.check([&](const Event&) { before = base_atk(p, 1, gb_laquari); });
  p.hand(chalice, 0);
  p.activate(chalice).pick(gb_laquari);
  p.end();
  p.check([&](const Event&) { after = base_atk(p, 1, gb_laquari); });
  p.start();
  setup(p.activated(chalice), "Forbidden Chalice was not activated");
  observed("Original ATK when tagged in " + std::to_string(before) + ", in the next turn after Chalice " + std::to_string(after));
  setup(before == 2100, "Laquari was not 2100 when tagged in");
  expect_rule(after == 2100, "Gladiator Beast rulings: a negation that ended does not take away the Summon by a Gladiator Beast");
}

// MST on Waboku, Heraklinos chained, Book of Moon on Heraklinos chained to it (or not, as a control).
inline void heraklinos_case(ConfAssets& a, int rule, bool trace, bool flip) {
  Play p(a, rule, trace);
  p.monster(gb_heraklinos, 1);
  p.backrow(waboku, 1);
  p.hand(sangan, 1);
  p.hand(mst, 0);
  if (flip) { p.hand(book_moon, 0); p.chain_when(book_moon, [&p] { return p.activated(gb_heraklinos); }); }
  p.chain(gb_heraklinos);
  p.activate(mst).pick(waboku);
  p.pick(sangan);
  if (flip) p.pick(gb_heraklinos);
  p.start();
  setup(p.activated(mst) && p.activated(gb_heraklinos), "The Chain did not form");
  if (flip) setup(p.activated(book_moon), "Book of Moon was not chained");
  observed("Waboku on the field " + yn(p.zone_has(1, LOCATION_SZONE, waboku)) + ", MST in GY " + yn(p.zone_has(0, LOCATION_GRAVE, mst)) + ";" + p.chain_text());
  expect_rule(p.zone_has(1, LOCATION_SZONE, waboku), "Heraklinos ruling: the negation resolves even if Heraklinos is not face-up on the field");
}

// Kristya destroyed by Dark Hole, with or without Skill Drain face-up.
inline void kristya_case(ConfAssets& a, int rule, bool trace, bool drain) {
  Play p(a, rule, trace);
  p.monster(kristya, 1);
  if (drain) p.faceup_st(skill_drain, 1);
  p.hand(dark_hole, 0);
  p.activate(dark_hole);
  p.start();
  setup(p.activated(dark_hole), "Dark Hole was not activated");
  observed("Kristya in the Graveyard " + yn(p.zone_has(1, LOCATION_GRAVE, kristya)) + ", in the Deck " + yn(p.zone_has(1, LOCATION_DECK, kristya)));
  if (drain) expect_rule(p.zone_has(1, LOCATION_GRAVE, kristya), "Kristya ruling: under Skill Drain it is not returned to the Deck");
  else expect_rule(p.zone_has(1, LOCATION_DECK, kristya), "Kristya: it is returned to the top of the Deck");
}

// Prodigy Tributed for Destiny HERO - Dasher. mode 0: D.D. Crow banishes it from the Graveyard;
// 1: Macro Cosmos is face-up, so it is banished when Tributed; 2: nothing else happens (control);
// 3: D.D. Crow banishes it, then Burial from a Different Dimension returns it to the GY before the End Phase.
inline void prodigy_case(ConfAssets& a, int rule, bool trace, int mode) {
  Play p(a, rule, trace);
  p.monster(infernal_prodigy, 0);
  p.hand(dasher, 0);
  p.deck(jerry_beans, 0);
  if (mode == 0 || mode == 3) { p.hand(dd_crow, 1); p.chain_when(dd_crow, [&p] { return p.zone_has(0, LOCATION_GRAVE, infernal_prodigy); }).pick(infernal_prodigy); }
  if (mode == 1) p.faceup_st(macro_cosmos, 1);
  p.summon(dasher);
  p.pick(infernal_prodigy);
  if (mode == 3) { p.hand(burial_dd, 0); p.activate(burial_dd).pick(infernal_prodigy); }
  p.end();
  p.start();
  setup(p.zone_has(0, LOCATION_MZONE, dasher), "Dasher was not Tribute Summoned");
  if (mode == 0 || mode == 3) setup(p.activated(dd_crow), "D.D. Crow was not activated");
  if (mode == 3) setup(p.activated(burial_dd) && p.zone_has(0, LOCATION_GRAVE, infernal_prodigy), "Prodigy was not returned to the GY");
  else if (mode != 2) setup(p.zone_has(0, LOCATION_REMOVED, infernal_prodigy), "Prodigy was not banished");
  int drawn = 0;
  for (const auto& e : p.draws) if (e.player == 0) ++drawn;
  observed("Prodigy banished " + yn(p.zone_has(0, LOCATION_REMOVED, infernal_prodigy)) + ", P0 draws in the End Phase " + std::to_string(drawn) + ";" + p.chain_text());
  if (mode == 3) expect_rule(drawn == 0, "Infernal Prodigy ruling: banished and then returned to the GY, it does not draw");
  else expect_rule(drawn == 1, "Infernal Prodigy ruling: it draws in the End Phase even if it was banished after being Tributed");
}

// Set Beckoning Light with Sangan in hand and Lyla in the Graveyard; D.D. Crow banishes Lyla in response, or nothing does.
inline void beckoning_case(ConfAssets& a, int rule, bool trace, bool crow) {
  Play p(a, rule, trace);
  p.backrow(beckoning_light, 0);
  p.hand(sangan, 0);
  p.grave(lyla, 0);
  if (crow) { p.hand(dd_crow, 1); p.chain_when(dd_crow, [&p] { return p.activated(beckoning_light); }).pick(lyla); }
  p.activate(beckoning_light);
  p.pick(lyla);
  p.start();
  setup(p.activated(beckoning_light), "Beckoning Light was not activated");
  if (crow) setup(p.activated(dd_crow), "D.D. Crow was not activated");
  observed("Sangan in hand " + yn(p.zone_has(0, LOCATION_HAND, sangan)) + ", Lyla in hand " + yn(p.zone_has(0, LOCATION_HAND, lyla)));
  if (crow) expect_rule(p.zone_has(0, LOCATION_HAND, sangan) && !p.zone_has(0, LOCATION_GRAVE, sangan),
                        "Beckoning Light ruling: with fewer LIGHT monsters than cards in hand it resolves without effect; nothing is discarded");
  else expect_rule(p.zone_has(0, LOCATION_GRAVE, sangan) && p.zone_has(0, LOCATION_HAND, lyla), "Beckoning Light: discard, then add");
}

// Gearframe equipped to Cyber Dragon in turn 1. In turn 2 the opponent destroys both with one Icarus Attack
// (both = true), or only Cyber Dragon with Dark Hole (both = false, a control: Gearframe is destroyed instead).
inline void union_both_destroyed(ConfAssets& a, int rule, bool trace, bool both) {
  Play p(a, rule, trace);
  p.monster(cyber_dragon, 0, 0);
  p.monster(gearframe, 0, 1);
  p.activate(gearframe).pick(cyber_dragon);
  p.end();
  if (both) {
    p.monster(bora_spear, 1);
    p.backrow(icarus_attack, 1);
    p.activate(icarus_attack).pick(bora_spear).pick(cyber_dragon).pick(gearframe);
  } else {
    p.hand(dark_hole, 1);
    p.activate(dark_hole);
  }
  p.check(noop);
  p.start();
  const uint32_t spell = both ? icarus_attack : dark_hole;
  setup(p.activated(gearframe) && p.activated(spell), "Gearframe was not equipped, or the destroying card was not activated");
  observed("Cyber Dragon on the field " + yn(p.zone_has(0, LOCATION_MZONE, cyber_dragon)) + ", in GY " + yn(p.zone_has(0, LOCATION_GRAVE, cyber_dragon)) +
           "; Gearframe in GY " + yn(p.zone_has(0, LOCATION_GRAVE, gearframe)) + ";" + p.chain_text());
  setup(p.zone_has(0, LOCATION_GRAVE, gearframe), "Gearframe was not destroyed");
  if (both) expect_rule(p.zone_has(0, LOCATION_GRAVE, cyber_dragon), "Union ruling: one effect destroying the Union and its monster destroys both");
  else expect_rule(p.zone_has(0, LOCATION_MZONE, cyber_dragon), "Union: destroyed instead of the equipped monster");
}

inline constexpr uint32_t dd_warrior_lady = 7572887, koaki_drago = 12435193, ehren = 44178886, iron_core = 36623431;

// Red Dragon Archfiend (or Blue-Eyes, a control) attacks a face-up Defense Position D.D. Warrior Lady in turn 2.
// D.D. Warrior, the card the Archfiend ruling names. Its effect is mandatory, so nothing is accepted.
inline constexpr uint32_t dd_warrior = 37043180;
inline void rda_dd_warrior(ConfAssets& a, int rule, bool trace, bool rda) {
  Play p(a, rule, trace);
  const uint32_t attacker = rda ? red_dragon_archfiend : blue_eyes;
  p.monster(dd_warrior, 0, 0, POS_FACEUP_DEFENSE);
  p.monster(attacker, 1);
  p.end();
  p.battle();
  p.attack(attacker, dd_warrior);
  p.check(noop);
  p.start();
  setup(!p.battles.empty(), "No battle");
  observed("D.D. Warrior activated " + yn(p.activated(dd_warrior)) + "; attacker banished " + yn(p.zone_has(1, LOCATION_REMOVED, attacker)) +
           ", on the field " + yn(p.zone_has(1, LOCATION_MZONE, attacker)) + ";" + p.chain_text());
  if (!rda) { expect_rule(p.zone_has(1, LOCATION_REMOVED, attacker), "D.D. Warrior banishes the monster it battled"); return; }
  setup(p.activated(red_dragon_archfiend), "Red Dragon Archfiend's effect did not activate");
  expect_rule(!p.activated(dd_warrior) && p.zone_has(1, LOCATION_MZONE, red_dragon_archfiend) && p.zone_has(0, LOCATION_GRAVE, dd_warrior),
              "Red Dragon Archfiend ruling: its effect resolves before D.D. Warrior can activate, so it is not banished");
}

inline void rda_ddwl(ConfAssets& a, int rule, bool trace, bool rda) {
  Play p(a, rule, trace);
  const uint32_t attacker = rda ? red_dragon_archfiend : blue_eyes;
  p.monster(dd_warrior_lady, 0, 0, POS_FACEUP_DEFENSE);
  p.monster(attacker, 1);
  p.accept(dd_warrior_lady);
  p.chain(dd_warrior_lady);
  p.end();
  p.battle();
  p.attack(attacker, dd_warrior_lady);
  p.check(noop);
  p.start();
  setup(!p.battles.empty(), "No battle");
  observed("D.D. Warrior Lady activated " + yn(p.activated(dd_warrior_lady)) + "; attacker banished " + yn(p.zone_has(1, LOCATION_REMOVED, attacker)) +
           ", on the field " + yn(p.zone_has(1, LOCATION_MZONE, attacker)) + ";" + p.chain_text());
  if (!rda) { expect_rule(p.zone_has(1, LOCATION_REMOVED, attacker), "D.D. Warrior Lady banishes the monster it battled"); return; }
  setup(p.activated(red_dragon_archfiend), "Red Dragon Archfiend's effect did not activate");
  expect_rule(p.zone_has(1, LOCATION_MZONE, red_dragon_archfiend) && p.zone_has(0, LOCATION_GRAVE, dd_warrior_lady),
              "Red Dragon Archfiend ruling: its effect resolves before D.D. Warrior Lady can activate, so it is not banished");
}

// Blue-Eyes attacks Koa'ki Meiru Drago (or Jerry Beans Man, a control) in Attack Position in turn 2; Tragoedia is in hand.
// Drago's controller sends an Iron Core from the hand in the End Phase of turn 1, so Drago is still there to be attacked.
inline void drago_tragoedia(ConfAssets& a, int rule, bool trace, bool drago) {
  Play p(a, rule, trace);
  const uint32_t defender = drago ? koaki_drago : jerry_beans;
  p.monster(defender, 0, 0);
  p.hand(tragoedia, 0);
  if (drago) p.hand(iron_core, 0);
  p.monster(blue_eyes, 1);
  p.accept(tragoedia);
  p.chain(tragoedia);
  p.end();
  p.battle();
  p.attack(blue_eyes, defender);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.zone_has(0, LOCATION_GRAVE, defender) && p.d.lp(0) == 8000 - (drago ? 1100 : 1250),
        "The defender was not destroyed by battle with damage");
  observed("Tragoedia offered " + yn(p.offered(tragoedia, 0)) + ", Summoned " + yn(p.zone_has(0, LOCATION_MZONE, tragoedia)));
  // The site's ruling has a battle-destroyed Drago still stop the Summon. The owner ruled the other way on
  // December 10, 2026, and a tournament game in the archive plays it so (DSENQ02 match 02).
  if (drago) expect_rule(p.zone_has(0, LOCATION_MZONE, tragoedia), "The owner's ruling: a Koa'ki Meiru Drago destroyed by battle no longer stops Tragoedia from being Special Summoned");
  else expect_rule(p.zone_has(0, LOCATION_MZONE, tragoedia), "Tragoedia is Special Summoned on battle damage");
}

// Blue-Eyes attacks an Attack Position Light and Darkness Dragon in turn 2; Tragoedia is in the defender's hand.
// The Dragon's negation is a mandatory quick effect and is chained, but a Dragon marked as destroyed by battle
// negates nothing when it resolves (its script reads the mark). In sub-step 5 the loser must already be marked.
inline constexpr uint32_t light_and_darkness_dragon = 47297616;
inline void ladd_tragoedia(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(light_and_darkness_dragon, 0, 0);
  p.hand(tragoedia, 0);
  p.hand(jerry_beans, 0);
  p.monster(blue_eyes, 1);
  p.accept(tragoedia);
  p.chain(tragoedia);
  p.end();
  p.battle();
  p.attack(blue_eyes, light_and_darkness_dragon);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.d.lp(0) == 7800 && !p.zone_has(0, LOCATION_MZONE, light_and_darkness_dragon),
        "Light and Darkness Dragon was not destroyed by battle with 200 damage");
  const bool chained = p.chain_text().find("CL2=P0:47297616") != std::string::npos;
  observed("Tragoedia offered " + yn(p.offered(tragoedia, 0)) + ", Special Summoned " + yn(p.moved(tragoedia, LOCATION_MZONE, LOCATION_HAND)) +
           "; the Dragon chained to it " + yn(chained) + ";" + p.chain_text());
  expect_rule(p.moved(tragoedia, LOCATION_MZONE, LOCATION_HAND),
              "A monster destroyed by battle is marked before sub-step 5: Light and Darkness Dragon does not negate Tragoedia");
}

// Ehren (or Blue-Eyes, a control) attacks a Set Ryko in turn 2; Ryko's Flip Effect can destroy Waboku.
inline void ehren_flip(ConfAssets& a, int rule, bool trace, bool use_ehren) {
  Play p(a, rule, trace);
  const uint32_t attacker = use_ehren ? ehren : blue_eyes;
  p.set_monster(ryko, 0, 0);
  p.monster(attacker, 1);
  p.backrow(waboku, 1);
  p.accept(ryko);
  p.chain(ryko);
  p.pick(waboku);
  p.end();
  p.battle();
  p.attack(attacker, ryko);
  p.check(noop);
  p.start();
  // Ehren shuffles Ryko away before damage calculation, so only the control has a battle message.
  // Ryko's own Flip Effect can then send it from the Deck to the GY, so the move is checked, not where Ryko ends.
  if (use_ehren) setup(p.activated(ehren) && p.moved(ryko, LOCATION_DECK, LOCATION_MZONE), "Ehren did not shuffle Ryko into the Deck");
  else setup(!p.battles.empty(), "No battle");
  observed("Ryko's Flip Effect offered " + yn(p.offered(ryko, 0)) + ", activated " + yn(p.activated(ryko)) + ";" + p.chain_text());
  expect_rule(p.activated(ryko), "Ehren ruling: a Set Flip monster shuffled into the Deck still activates its Flip Effect after damage calculation");
}

// ---------------------------------------------------------------- Damage Step sub-steps 5 and 6 (562-570)
// Edison's Damage Step: sub-step 5 deals the damage and resolves the effects that activate on battle damage (and
// Red Dragon Archfiend's destruction) on a Chain of their own, with the monsters that lost the battle still
// applying their effects; sub-step 6 has the "after damage calculation" effects and the Flip Effects.
inline constexpr uint32_t snowman_eater = 91133740, parshath = 18036057, arm_shield = 96008713, condenser = 28378427,
  reckless_greed = 37576645, marshmallon = 31305911;
// Recorded on the engine before the sub-step 5 window (hardening r5); see kinds_between.
inline const std::string ORDINARY_BATTLE_KINDS = " 111 91 2 2 16(0) 16(0) 50 2 2 16(0) 16(0) 114";
// What the defender (player 0) and the attacker are sent in that ordinary battle, byte for byte (player_stream).
inline const std::string ORDINARY_BATTLE_STREAM[2] = {
  " | 6f 01 04 00 01 b8 0b 00 00 c4 09 00 00 00 00 04 00 01 d6 06 00 00 00 00 00 00 01 | 5b 00 e2 04 00 00 | 02 01 00 2b 00 00 00"
  " | 10 00 00 00 00 00 00 02 08 00 00 00 08 | 32 67 a7 68 01 00 04 00 01 00 10 00 05 21 00 00 00 | 02 01 00 2c 00 00 00"
  " | 10 00 00 00 00 00 00 88 00 00 00 00 00 | 72",
  " | 6f 01 04 00 01 b8 0b 00 00 c4 09 00 00 00 00 04 00 01 d6 06 00 00 00 00 00 00 01 | 5b 00 e2 04 00 00 | 02 01 01 2b 00 00 00"
  " | 10 01 00 00 00 00 00 00 08 00 00 02 08 | 32 67 a7 68 01 00 04 00 01 00 10 00 05 21 00 00 00 | 02 01 01 2c 00 00 00"
  " | 10 01 00 00 00 00 00 00 00 00 00 88 00 | 72"};
inline const std::string EFFECT_DAMAGE_CALC_KINDS =
  " 111 91 73 50 74 2 2 12 70 71 16(0) 16(0) 72 2 18 19 50 62 63 73 74 16(0) 16(0) 50 2 2 16(0) 16(0) 114";

// The whole chain log is exactly these (Chain Link number, card) pairs, in order.
inline bool links_are(const Play& p, std::initializer_list<std::pair<int, uint32_t>> want) {
  if (p.links.size() != want.size()) return false;
  size_t i = 0;
  for (const auto& w : want) { if (p.links[i].chain != w.first || p.links[i].code != w.second) return false; ++i; }
  return true;
}
// Message kinds from the first `from` to the next `to`, inclusive. A chain prompt shows how many cards it offers,
// so a prompt nobody could answer (0) is told apart from a real one.
inline std::string kinds_between(const Play& p, int from, int to) {
  std::ostringstream s;
  bool on = false;
  for (const auto& e : p.log) {
    if (!on && e.kind == from) on = true;
    if (!on) continue;
    s << ' ' << e.kind;
    if (e.kind == MSG_SELECT_CHAIN) s << '(' << e.cards.size() << ')';
    if (e.kind == to && e.kind != from) break;
  }
  return s.str();
}
// Prompts with something to choose, from the first `from` message on.
inline int real_prompts_after(const Play& p, int from) {
  int n = 0;
  bool on = false;
  for (const auto& e : p.log) {
    if (!on && e.kind == from) on = true;
    if (!on) continue;
    if (e.kind == MSG_SELECT_CHAIN && !e.cards.empty()) ++n;
    if (e.kind == MSG_SELECT_EFFECTYN || e.kind == MSG_SELECT_YESNO || e.kind == MSG_SELECT_CARD || e.kind == MSG_SELECT_OPTION) ++n;
    if (e.kind == MSG_DAMAGE_STEP_END) break;
  }
  return n;
}

// True once the core has announced sub-step 6 ("after damage calculation", hint 43) after a damage calculation.
inline bool substep6_started(const Play& p) {
  bool battle = false;
  for (const auto& m : p.raw) {
    if (m[0] == MSG_BATTLE) battle = true;
    if (battle && m.size() == 7 && m[0] == MSG_HINT && m[1] == 1 && m[3] == 43) return true;
  }
  return false;
}
// Whether this player's monster of that code is marked as destroyed by battle (it is from sub-step 5 on).
inline bool battle_marked(const Play& p, int player, uint32_t code) {
  for (card* c : p.zone(player, LOCATION_MZONE))
    if (c->data.code == code) return c->is_status(STATUS_BATTLE_DESTROYED);
  return false;
}
// What one player is sent from the first damage calculation to the end of that Damage Step, byte for byte: every
// message that is not addressed to a player, and the prompts and hints addressed to this one.
inline std::string player_stream(const Play& p, int player) {
  std::ostringstream s;
  bool on = false;
  for (const auto& m : p.raw) {
    if (!on && m[0] == MSG_BATTLE) on = true;
    if (!on) continue;
    const bool prompt = m[0] >= MSG_SELECT_BATTLECMD && m[0] <= MSG_SELECT_UNSELECT_CARD;
    const int to = m[0] == MSG_HINT ? m[2] : prompt ? m[1] : player;
    if (to == player) {
      s << " |" << std::hex;
      for (byte b : m) s << ' ' << std::setw(2) << std::setfill('0') << int(b);
      s << std::dec;
    }
    if (m[0] == MSG_DAMAGE_STEP_END) break;
  }
  return s.str();
}
// Prompts with something to choose that this player is sent in that span.
inline int player_prompts(const Play& p, int player) {
  int n = 0;
  bool on = false;
  for (const auto& m : p.raw) {
    if (!on && m[0] == MSG_BATTLE) on = true;
    if (!on) continue;
    if (m[0] >= MSG_SELECT_BATTLECMD && m[0] <= MSG_SELECT_UNSELECT_CARD && m[1] == player && !(m[0] == MSG_SELECT_CHAIN && m[2] == 0)) ++n;
    if (m[0] == MSG_DAMAGE_STEP_END) break;
  }
  return n;
}
struct BattleStreams {
  std::string to[2];
  int prompts[2] = {0, 0};
  bool battle = false, offered = false, activated = false;
};
// Blue-Eyes attacks Jerry Beans Man in turn 2, or attacks directly. `extra` adds the cards of the case and
// `watch` is the card whose offers are reported.
inline BattleStreams battle_streams(ConfAssets& a, int rule, bool trace, bool direct, uint32_t watch, const std::function<void(Play&)>& extra) {
  Play p(a, rule, trace);
  if (!direct) p.monster(jerry_beans, 0, 0);
  p.monster(blue_eyes, 1);
  if (extra) extra(p);
  p.end();
  p.battle();
  if (direct) p.attack(blue_eyes); else p.attack(blue_eyes, jerry_beans);
  p.check(noop);
  p.start();
  BattleStreams out;
  out.battle = !p.battles.empty() && p.d.lp(0) == 8000 - (direct ? 3000 : 1250);
  for (int player = 0; player < 2; ++player) { out.to[player] = player_stream(p, player); out.prompts[player] = player_prompts(p, player); }
  out.offered = watch && p.offered(watch);
  out.activated = watch && p.activated(watch);
  return out;
}

// Effect Veiler (0 ATK) attacks a Set Ryko (100 DEF) in turn 2. Its controller takes 100 and Special Summons
// Tragoedia. Ryko's controller answers yes to "destroy a card" and takes Tragoedia if it is among the targets.
inline void substep5_summon_is_flip_target(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.set_monster(ryko, 0, 0);
  p.monster(effect_veiler, 1);
  p.hand(tragoedia, 1);
  p.hand(blue_eyes, 1);
  p.accept(tragoedia);
  p.chain(tragoedia);
  p.yesno_answers = {1};
  p.pick(tragoedia);
  bool asked = false, listed = false;
  p.hook = [&](const Event& e) {
    if (e.kind == MSG_SELECT_YESNO && e.player == 0 && p.activated(ryko)) asked = true;
    if (e.kind == MSG_SELECT_CARD && e.player == 0 && asked) listed = listed || Play::listed(e.cards, tragoedia);
    return false;
  };
  p.end();
  p.battle();
  p.attack(effect_veiler, ryko);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && !p.damage.empty() && p.activated(ryko) && asked && p.activated(tragoedia),
        "No battle damage, Ryko did not ask for a target, or Tragoedia did not activate");
  observed("Tragoedia among Ryko's targets " + yn(listed) + ", destroyed " + yn(p.zone_has(1, LOCATION_GRAVE, tragoedia)) + ";" + p.chain_text());
  expect_rule(listed && p.zone_has(1, LOCATION_GRAVE, tragoedia),
              "Damage Step sub-steps: Tragoedia is Special Summoned in sub-step 5, so a Flip Effect activated in sub-step 6 can target it");
}

// Blue-Eyes (with Tragoedia in the defender's hand) or Airknight Parshath attacks an Attack Position D.D. Warrior Lady.
inline void damage_trigger_then_ddwl(ConfAssets& a, int rule, bool trace, bool use_parshath) {
  Play p(a, rule, trace);
  const uint32_t attacker = use_parshath ? parshath : blue_eyes;
  const uint32_t first = use_parshath ? parshath : tragoedia;
  p.monster(dd_warrior_lady, 0, 0);
  if (use_parshath) p.deck(blue_eyes, 1);
  else { p.hand(tragoedia, 0); p.hand(jerry_beans, 0); }
  p.monster(attacker, 1);
  p.accept(tragoedia);
  p.accept(dd_warrior_lady);
  p.chain(tragoedia);
  p.chain(dd_warrior_lady);
  p.end();
  p.battle();
  p.attack(attacker, dd_warrior_lady);
  p.check(noop);
  p.start();
  setup(!p.damage.empty() && p.activated(first) && p.activated(dd_warrior_lady) && p.zone_has(1, LOCATION_REMOVED, attacker),
        "No battle damage, or the damage effect or D.D. Warrior Lady did not activate and resolve");
  observed("Chains:" + p.chain_text());
  expect_rule(links_are(p, {{1, first}, {1, dd_warrior_lady}}),
              "Damage Step sub-steps: effects that activate on battle damage form their own Chain in sub-step 5, before D.D. Warrior Lady in sub-step 6");
}

// Blue-Eyes attacks an Attack Position Archlord Kristya in turn 2; Tragoedia is in the defender's hand.
inline void kristya_tragoedia(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(kristya, 0, 0);
  p.hand(tragoedia, 0);
  p.hand(jerry_beans, 0);
  p.monster(blue_eyes, 1);
  p.accept(tragoedia);
  p.chain(tragoedia);
  p.end();
  p.battle();
  p.attack(blue_eyes, kristya);
  p.check(noop);
  p.start();
  setup(!p.zone_has(0, LOCATION_MZONE, kristya) && p.zone_has(0, LOCATION_DECK, kristya) && !p.damage.empty(),
        "Kristya was not destroyed by battle with damage and returned to the Deck");
  observed("Tragoedia offered " + yn(p.offered(tragoedia, 0)) + ", Summoned " + yn(p.zone_has(0, LOCATION_MZONE, tragoedia)));
  // As 560A: the site's ruling names Kristya beside Drago; the owner's ruling on Drago is applied to both.
  expect_rule(p.zone_has(0, LOCATION_MZONE, tragoedia),
              "By the owner's ruling on Koa'ki Meiru Drago: an Archlord Kristya destroyed by battle no longer stops Tragoedia from being Special Summoned");
}

// Blue-Eyes attacks directly in turn 2; the defender controls nothing and has Gorz in hand.
inline void gorz_direct(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.hand(gorz, 0);
  p.monster(blue_eyes, 1);
  p.accept(gorz);
  p.chain(gorz);
  p.end();
  p.battle();
  p.attack(blue_eyes);
  p.check(noop);
  p.start();
  setup(!p.damage.empty(), "No direct attack damage");
  const bool token = p.zone_has(0, LOCATION_MZONE, 44330099);
  observed("Gorz Summoned " + yn(p.zone_has(0, LOCATION_MZONE, gorz)) + ", token " + yn(token) + (token ? ", token ATK " + atk_text(p, 0, 1) : "") + ";" + p.chain_text());
  expect_rule(p.zone_has(0, LOCATION_MZONE, gorz) && token && atk_text(p, 0, 1) == "3000",
              "Gorz is Special Summoned on the direct attack's damage and its token has ATK equal to that damage");
}

// Red Dragon Archfiend attacks a Set Ryko or Snowman Eater in turn 2. The flipped monster's controller destroys Archfiend.
inline void rda_flip(ConfAssets& a, int rule, bool trace, uint32_t flip) {
  Play p(a, rule, trace);
  p.set_monster(flip, 0, 0);
  p.monster(red_dragon_archfiend, 1);
  if (flip == ryko) p.yesno_answers = {1};
  p.pick(red_dragon_archfiend);
  p.end();
  p.battle();
  p.attack(red_dragon_archfiend, flip);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.activated(red_dragon_archfiend), "No battle, or Red Dragon Archfiend's effect did not activate");
  int flip_at = p.link_index(flip);
  observed("Chains:" + p.chain_text() + "; the Flip Effect activated from location " + (flip_at < 0 ? std::string("none") : std::to_string(p.links[flip_at].location)) +
           "; Archfiend destroyed " + yn(p.zone_has(1, LOCATION_GRAVE, red_dragon_archfiend)));
  expect_rule(p.activated(flip), "Red Dragon Archfiend ruling: a Flip Effect still activates after Archfiend's effect destroyed the Flip monster");
  expect_rule(links_are(p, {{1, red_dragon_archfiend}, {1, flip}}),
              "Red Dragon Archfiend ruling: its destruction resolves first; the Flip Effect activates afterwards on a new Chain");
  expect_rule(p.links[flip_at].location == LOCATION_GRAVE && p.zone_has(1, LOCATION_GRAVE, red_dragon_archfiend),
              "The Flip monster was already destroyed by Archfiend's effect when its Flip Effect activated, and that effect resolved");
}

// Red Dragon Archfiend (or Blue-Eyes, a control) attacks a face-up Defense Position Giant Rat in turn 2.
inline void rda_recruiter(ConfAssets& a, int rule, bool trace, bool rda) {
  Play p(a, rule, trace);
  const uint32_t attacker = rda ? red_dragon_archfiend : blue_eyes;
  p.monster(giant_rat, 0, 0, POS_FACEUP_DEFENSE);
  p.deck(giant_rat, 0);
  p.monster(attacker, 1);
  p.accept(giant_rat);
  p.chain(giant_rat);
  p.end();
  p.battle();
  p.attack(attacker, giant_rat);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.zone_has(0, LOCATION_GRAVE, giant_rat), "No battle, or Giant Rat was not destroyed");
  uint32_t reason = 0;
  for (const auto& m : p.moves) if (m.from.code == giant_rat && m.from.location == LOCATION_MZONE && m.to.location == LOCATION_GRAVE) reason = m.reason;
  observed("Giant Rat destroyed by battle " + yn(reason & REASON_BATTLE) + ", by an effect " + yn(reason & REASON_EFFECT) + "; its effect offered " +
           yn(p.offered(giant_rat, 0)) + ", activated " + yn(p.activated(giant_rat)) + ";" + p.chain_text());
  if (!rda) { expect_rule(p.activated(giant_rat) && (reason & REASON_BATTLE), "Giant Rat activates when destroyed by battle"); return; }
  setup(p.activated(red_dragon_archfiend), "Red Dragon Archfiend's effect did not activate");
  expect_rule(!p.activated(giant_rat) && !p.offered(giant_rat, 0) && (reason & REASON_EFFECT) && !(reason & REASON_BATTLE),
              "Red Dragon Archfiend ruling: a monster its effect destroys was destroyed by that effect, so a \"destroyed by battle\" effect does not activate");
}

// D.D. Warrior Lady attacks a Set Ryko in turn 2. Ryko's controller answers no to "destroy a card".
inline void ddwl_vs_flip(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.set_monster(ryko, 0, 0);
  p.monster(dd_warrior_lady, 1);
  p.accept(dd_warrior_lady);
  p.chain(dd_warrior_lady);
  p.yesno_answers = {0};
  p.end();
  p.battle();
  p.attack(dd_warrior_lady, ryko);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.activated(ryko) && p.activated(dd_warrior_lady), "No battle, or one of the two effects did not activate");
  observed("Chains:" + p.chain_text() + "; both banished " + yn(p.zone_has(0, LOCATION_REMOVED, ryko) && p.zone_has(1, LOCATION_REMOVED, dd_warrior_lady)));
  expect_rule(links_are(p, {{1, ryko}, {2, dd_warrior_lady}}),
              "D.D. Warrior Lady ruling: against a Flip monster both activate on one Chain, the Flip Effect as Chain Link 1");
}

// Blue-Eyes attacks in turn 2; both players have a Set Shrink, and the attacker's controller a Set Divine Wrath.
// sub-step 5: the defender is Jerry Beans Man and Tragoedia activates on the damage. sub-step 6: the defender is
// D.D. Warrior Lady and its effect activates. Divine Wrath answers that activation.
inline void no_atk_modifier_after_calc(ConfAssets& a, int rule, bool trace, bool substep5) {
  Play p(a, rule, trace);
  const uint32_t answered = substep5 ? tragoedia : dd_warrior_lady;
  p.monster(substep5 ? jerry_beans : dd_warrior_lady, 0, 0);
  if (substep5) { p.hand(tragoedia, 0); p.hand(jerry_beans, 0); }
  p.backrow(shrink, 0, 0);
  p.monster(blue_eyes, 1);
  p.backrow(shrink, 1, 0);
  p.backrow(wrath, 1, 1);
  p.hand(jerry_beans, 1);
  p.accept(answered);
  p.chain(answered);
  p.chain_when(wrath, [&p, answered] { return p.activated(answered); });
  bool shrink_before = false, shrink_after = false, wrath_seen = false, in_substep6 = false;
  p.hook = [&](const Event& e) {
    if (e.kind == MSG_SELECT_CHAIN && Play::listed(e.cards, shrink) && p.d.phase() == PHASE_DAMAGE)
      (p.battles.empty() ? shrink_before : shrink_after) = true;
    // What tells the two windows apart is the hint that opens sub-step 6 (substep6_started): it has not been
    // sent when the Counter Trap can answer in sub-step 5. The monster that lost the battle is marked in both.
    if (e.kind == MSG_SELECT_CHAIN && Play::listed(e.cards, wrath) && p.activated(answered) && !wrath_seen) {
      wrath_seen = true;
      in_substep6 = substep6_started(p);
    }
    return false;
  };
  p.end();
  p.battle();
  p.attack(blue_eyes, substep5 ? jerry_beans : dd_warrior_lady);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && shrink_before && p.activated(answered),
        "No battle, Shrink was never offered before damage calculation, or the answered effect did not activate");
  observed("Shrink offered in the Damage Step before damage calculation " + yn(shrink_before) + ", after it " + yn(shrink_after) +
           "; negated links " + std::to_string(p.negated.size()) + "; sub-step 6 had started when Divine Wrath answers " + yn(in_substep6) + ";" + p.chain_text());
  expect_rule(!shrink_after, "Damage Step sub-steps: an ATK-modifying card cannot be activated after damage calculation");
  expect_rule(wrath_seen && in_substep6 == !substep5, substep5
              ? "Damage Step sub-steps: an effect that activates on battle damage is answered in sub-step 5, before sub-step 6 starts"
              : "Damage Step sub-steps: an after-damage-calculation effect is answered in sub-step 6");
  expect_rule(links_are(p, {{1, answered}, {2, wrath}}) && p.negated.size() == 1,
              "Damage Step sub-steps: a Counter Trap can answer an effect activated after damage calculation");
}

// Blue-Eyes attacks an Attack Position Jerry Beans Man in turn 2, with nothing that triggers on the battle.
// extra 1: the defender has a Tragoedia in the Deck, which the core queues on every damage and always drops.
// extra 2: the defender has Gorz in hand, which cannot be Summoned while Jerry Beans Man is on the field.
inline void ordinary_battle(ConfAssets& a, int rule, bool trace, int extra) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0);
  if (extra == 1) p.deck(tragoedia, 0);
  if (extra == 2) { p.hand(gorz, 0); p.accept(gorz); p.chain(gorz); }
  p.monster(blue_eyes, 1);
  p.end();
  p.battle();
  p.attack(blue_eyes, jerry_beans);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.zone_has(0, LOCATION_GRAVE, jerry_beans) && p.d.lp(0) == 8000 - 1250, "The battle did not destroy Jerry Beans Man for 1250");
  const std::string kinds = kinds_between(p, MSG_BATTLE, MSG_DAMAGE_STEP_END);
  observed("Messages from damage calculation to the end of the Damage Step:" + kinds);
  observed("Prompts with something to choose in that span: " + std::to_string(real_prompts_after(p, MSG_BATTLE)) +
           (extra == 2 ? "; Gorz Summoned " + yn(p.zone_has(0, LOCATION_MZONE, gorz)) : ""));
  expect_rule(real_prompts_after(p, MSG_BATTLE) == 0, "An ordinary battle asks neither player anything after damage calculation");
  if (extra == 2) expect_rule(!p.zone_has(0, LOCATION_MZONE, gorz), "Gorz cannot be Special Summoned while its controller's monster is still on the field");
  else expect_rule(kinds == ORDINARY_BATTLE_KINDS, "An ordinary battle sends exactly the messages it sent before the sub-step 5 window existed");
}

// Blue-Eyes attacks Jerry Beans Man in turn 2. The defender's Magical Arm Shield takes Gene-Warped Warwolf and
// makes Blue-Eyes battle it (an effect-run damage calculation); the defender takes 1000 with Tragoedia in hand.
inline void effect_damage_calculation(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0);
  p.backrow(arm_shield, 0, 0);
  p.hand(tragoedia, 0);
  p.hand(jerry_beans, 0);
  p.monster(blue_eyes, 1, 0);
  p.monster(warwolf, 1, 1);
  p.chain_when(arm_shield, [&p] { return p.seen(MSG_ATTACK); });
  p.pick(warwolf);
  p.accept(tragoedia);
  p.chain(tragoedia);
  p.end();
  p.battle();
  p.attack(blue_eyes, jerry_beans);
  p.check(noop);
  p.start();
  setup(p.activated(arm_shield) && !p.battles.empty() && p.zone_has(1, LOCATION_GRAVE, warwolf) && p.d.lp(0) == 7000,
        "Magical Arm Shield did not make Blue-Eyes destroy Gene-Warped Warwolf for 1000");
  const std::string kinds = kinds_between(p, MSG_BATTLE, MSG_DAMAGE_STEP_END);
  observed("Tragoedia Summoned " + yn(p.zone_has(0, LOCATION_MZONE, tragoedia)) + ";" + p.chain_text());
  observed("Messages from damage calculation to the end of that Damage Step:" + kinds);
  expect_rule(p.zone_has(0, LOCATION_MZONE, tragoedia), "Tragoedia is Special Summoned on damage from an effect-run damage calculation");
  expect_rule(kinds == EFFECT_DAMAGE_CALC_KINDS, "An effect-run damage calculation sends exactly the messages it sent before the sub-step 5 window existed");
}

// Red Dragon Archfiend attacks Jerry Beans Man in turn 2. The defender's Magical Arm Shield takes a Defense Position
// Gene-Warped Warwolf and makes Archfiend battle it: an effect-run damage calculation, which has no sub-steps.
inline void rda_effect_damage_calculation(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0);
  p.monster(mystical_elf, 0, 1, POS_FACEUP_DEFENSE);
  p.backrow(arm_shield, 0, 0);
  p.monster(red_dragon_archfiend, 1, 0);
  p.monster(warwolf, 1, 1, POS_FACEUP_DEFENSE);
  p.chain_when(arm_shield, [&p] { return p.seen(MSG_ATTACK); });
  p.pick(warwolf);
  p.end();
  p.battle();
  p.attack(red_dragon_archfiend, jerry_beans);
  p.check(noop);
  p.start();
  setup(p.activated(arm_shield) && !p.battles.empty() && p.zone_has(1, LOCATION_GRAVE, warwolf),
        "Magical Arm Shield did not make Red Dragon Archfiend destroy Gene-Warped Warwolf");
  observed("Archfiend's effect activated " + yn(p.activated(red_dragon_archfiend)) + ", Mystical Elf destroyed " + yn(p.zone_has(0, LOCATION_GRAVE, mystical_elf)) + ";" + p.chain_text());
  expect_rule(p.activated(red_dragon_archfiend) && p.zone_has(0, LOCATION_GRAVE, mystical_elf),
              "Red Dragon Archfiend still destroys Defense Position monsters after an effect-run damage calculation");
}

// Ehren attacks a Set Flip monster in turn 2 and shuffles it into the Deck; its Flip Effect then activates and
// resolves with the card in the Deck. kind: 0 Morphing Jar, 1 Night Assailant, 2 Super-Nimble Mega Hamster,
// 3 Snowman Eater, 4 Penguin Soldier (an optional Flip Effect, so its controller is asked about a card in the Deck).
inline void ehren_flip_from_deck(ConfAssets& a, int rule, bool trace, int kind) {
  Play p(a, rule, trace);
  const uint32_t flips[] = {morphing_jar, night_assailant, mega_hamster, snowman_eater, penguin_soldier};
  const uint32_t flip = flips[kind];
  p.set_monster(flip, 0, 0);
  p.monster(ehren, 1);
  if (kind == 0)
    for (int player = 0; player < 2; ++player) {
      p.hand(jerry_beans, player);
      for (int i = 0; i < 6; ++i) p.deck(warwolf, player);
    }
  if (kind == 2) { p.deck(nimble_momonga, 0); p.yesno_answers.push_back(1); }
  p.accept(flip);
  p.chain(flip);
  if (kind == 1 || kind == 3 || kind == 4) p.pick(ehren);
  p.end();
  p.battle();
  p.attack(ehren, flip);
  p.check(noop);
  p.start();
  setup(p.activated(ehren) && p.moved(flip, LOCATION_DECK, LOCATION_MZONE), "Ehren did not shuffle the Set monster into the Deck");
  const bool activated = p.activated(flip);
  bool resolved = false;
  std::string text;
  if (kind == 0) {
    resolved = p.zone_count(0, LOCATION_HAND) == 5 && p.zone_count(1, LOCATION_HAND) == 5;
    text = "hands " + std::to_string(p.zone_count(0, LOCATION_HAND)) + " and " + std::to_string(p.zone_count(1, LOCATION_HAND));
  } else if (kind == 2) {
    resolved = p.zone_has(0, LOCATION_MZONE, nimble_momonga);
    text = "Nimble Momonga Summoned " + yn(resolved);
  } else if (kind == 4) {
    resolved = p.zone_has(1, LOCATION_HAND, ehren);
    text = "Ehren returned to the hand " + yn(resolved);
  } else {
    resolved = p.zone_has(1, LOCATION_GRAVE, ehren);
    text = "Ehren destroyed " + yn(resolved);
  }
  observed("Flip Effect offered " + yn(p.offered(flip, 0)) + ", activated " + yn(activated) + "; " + text + ";" + p.chain_text());
  expect_rule(activated && resolved, "Ehren ruling: the Flip Effect of a Set monster shuffled into the Deck activates and resolves as it would on the field");
}

// Turn 1: player 0 gives Warwolf for player 1's Set Penguin Soldier with Creature Swap. Turn 2: player 1 Summons
// Ehren, attacks the Set Penguin Soldier and shuffles it into its owner's Deck, which is player 1's. The Flip
// Effect is still the effect of the player who controlled the monster when it was flipped.
inline void ehren_flip_swapped(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.monster(warwolf, 0, 0);
  p.hand(creature_swap, 0);
  p.set_monster(penguin_soldier, 1, 0);
  p.hand(ehren, 1);
  p.accept(penguin_soldier);
  int asked = -1, card_controller = -1, card_location = 0;
  p.hook = [&](const Event& e) {
    if (e.kind == MSG_SELECT_EFFECTYN && e.cards.at(0).code == penguin_soldier) {
      asked = e.player; card_controller = e.cards[0].controller; card_location = e.cards[0].location;
    }
    return false;
  };
  p.activate(creature_swap);
  p.end();
  p.summon(ehren);
  p.battle();
  p.attack(ehren, penguin_soldier);
  p.check(noop);
  p.start();
  setup(p.activated(creature_swap) && p.activated(ehren) && p.moved(penguin_soldier, LOCATION_DECK, LOCATION_MZONE) && p.zone_has(1, LOCATION_DECK, penguin_soldier),
        "Ehren did not shuffle the Set Penguin Soldier into its owner's Deck");
  int activator = -1;
  for (const auto& l : p.links) if (l.code == penguin_soldier) activator = l.player;
  observed("Flip Effect offered to player " + std::to_string(asked) + " on a card of player " + std::to_string(card_controller) + " in location " +
           std::to_string(card_location) + "; activated by player " + std::to_string(activator) + ";" + p.chain_text());
  expect_rule(asked == 0 && activator == 0 && card_controller == 1 && card_location == LOCATION_DECK,
              "Ehren ruling: the Flip Effect of a monster shuffled into its owner's Deck is activated by the player who controlled the monster");
}

// A card that cannot answer the battle must not show in either player's messages. Each case plays the battle
// without the card and with it, and compares what each player is sent.
// kind 0 Gorz in the defender's hand while its monster is on the field; 1 Tragoedia in the attacker's hand;
// 2 Tragoedia in the defender's hand with no free Monster Zone; 3 Damage Condenser in the defender's hand;
// 4 the defender's Set Damage Condenser with no card to discard; 5 the attacker's Set Damage Condenser.
inline void silent_substep5(ConfAssets& a, int rule, bool trace, int kind) {
  const uint32_t cards[] = {gorz, tragoedia, tragoedia, condenser, condenser, condenser};
  auto common = [kind](Play& p) {
    if (kind == 2) for (int zone = 1; zone < 5; ++zone) p.monster(warwolf, 0, zone);
    if (kind == 4) p.deck(mystical_elf, 0);
    if (kind == 5) { p.hand(warwolf, 1); p.deck(mystical_elf, 1); }
  };
  auto with_card = [kind, &common, &cards](Play& p) {
    common(p);
    if (kind == 0) p.hand(gorz, 0);
    if (kind == 1) p.hand(tragoedia, 1);
    if (kind == 2) p.hand(tragoedia, 0);
    if (kind == 3) p.hand(condenser, 0);
    if (kind == 4) p.backrow(condenser, 0, 0);
    if (kind == 5) p.backrow(condenser, 1, 0);
    p.accept(cards[kind]);
    p.chain(cards[kind]);
  };
  const BattleStreams without = battle_streams(a, rule, trace, false, 0, common);
  const BattleStreams with = battle_streams(a, rule, trace, false, cards[kind], with_card);
  setup(without.battle && with.battle, "The battle did not destroy Jerry Beans Man for 1250");
  const bool same0 = with.to[0] == without.to[0], same1 = with.to[1] == without.to[1];
  observed("Defender's messages the same with and without the card " + yn(same0) + ", attacker's " + yn(same1) +
           "; the card offered " + yn(with.offered) + (kind == 0 ? "; defender's messages without the card:" + without.to[0] : ""));
  expect_rule(same0 && same1 && !with.offered, "Damage Step sub-step 5: a card that cannot answer the battle changes neither player's messages");
  if (kind == 0)
    expect_rule(without.to[0] == ORDINARY_BATTLE_STREAM[0] && without.to[1] == ORDINARY_BATTLE_STREAM[1],
                "An ordinary battle sends each player exactly the bytes it sent before the sub-step 5 window existed");
}

// The holder of a card that can answer is asked once and declines; the opponent is sent what it is sent without it.
// kind 0 Gorz on a direct attack; 1 the defender's Set Damage Condenser with a card to discard and a monster to Summon.
inline void declined_substep5(ConfAssets& a, int rule, bool trace, int kind) {
  const uint32_t watched = kind == 0 ? gorz : condenser;
  auto common = [kind](Play& p) { if (kind == 1) { p.hand(warwolf, 0); p.deck(mystical_elf, 0); } };
  auto with_card = [kind, &common](Play& p) {
    common(p);
    if (kind == 0) p.hand(gorz, 0); else p.backrow(condenser, 0, 0);
  };
  const BattleStreams without = battle_streams(a, rule, trace, kind == 0, 0, common);
  const BattleStreams with = battle_streams(a, rule, trace, kind == 0, watched, with_card);
  setup(without.battle && with.battle && with.offered && !with.activated, "No battle, or the card was not offered and declined");
  const bool same = with.to[1] == without.to[1];
  observed("Attacker's messages the same with and without the card " + yn(same) + "; prompts with something to choose: holder " +
           std::to_string(with.prompts[0]) + ", attacker " + std::to_string(with.prompts[1]));
  expect_rule(same && with.prompts[0] == 1 && with.prompts[1] == 0,
              "Damage Step sub-step 5: only the holder of a card that can answer is asked, and declining leaves the opponent's messages unchanged");
}

// Blue-Eyes attacks Jerry Beans Man in turn 2. The defender has a Set Damage Condenser, a card to discard and
// Mystical Elf in the Deck. Damage Condenser answers the battle damage in sub-step 5 and not later.
inline void condenser_substep5(ConfAssets& a, int rule, bool trace, bool activate) {
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0);
  p.backrow(condenser, 0, 0);
  p.hand(warwolf, 0);
  p.deck(mystical_elf, 0);
  p.monster(blue_eyes, 1);
  if (activate) p.chain(condenser);
  int in5 = 0, later = 0;
  bool loser_marked = false;
  p.hook = [&](const Event& e) {
    if (e.kind == MSG_SELECT_CHAIN && Play::listed(e.cards, condenser) && !p.battles.empty()) {
      ++(substep6_started(p) ? later : in5);
      loser_marked = loser_marked || battle_marked(p, 0, jerry_beans);
    }
    return false;
  };
  p.end();
  p.battle();
  p.attack(blue_eyes, jerry_beans);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.d.lp(0) == 8000 - 1250, "The battle did not deal 1250");
  observed("Damage Condenser offered in sub-step 5 " + std::to_string(in5) + " times, later " + std::to_string(later) + " times; activated " +
           yn(p.activated(condenser)) + "; battle loser marked at an offer " + yn(loser_marked) + "; Mystical Elf Summoned " +
           yn(p.zone_has(0, LOCATION_MZONE, mystical_elf)) + ";" + p.chain_text());
  expect_rule(in5 == 1 && later == 0, "Damage Step sub-step 5: a Trap that answers battle damage is offered in sub-step 5 only");
  if (activate) expect_rule(p.activated(condenser) && p.zone_has(0, LOCATION_MZONE, mystical_elf), "Damage Condenser resolves in sub-step 5");
}

// Blue-Eyes attacks Jerry Beans Man in turn 2. The defender has a Set Trap with a planted script: a free-chain
// effect that may be activated at any point of the Damage Step, which no pool card has. It cannot start a Chain in
// sub-step 5, and it can in sub-step 6 as before.
inline void free_chain_substep5(ConfAssets& a, int rule, bool trace) {
  struct Planted {
    ConfAssets& assets;
    explicit Planted(ConfAssets& x) : assets(x) {
      assets.plant("c96008713.lua",
        "function c96008713.initial_effect(c)\n"
        "\tlocal e1=Effect.CreateEffect(c)\n"
        "\te1:SetType(EFFECT_TYPE_ACTIVATE)\n"
        "\te1:SetProperty(EFFECT_FLAG_DAMAGE_STEP)\n"
        "\te1:SetCode(EVENT_FREE_CHAIN)\n"
        "\tc:RegisterEffect(e1)\n"
        "end\n");
    }
    ~Planted() { assets.unplant("c96008713.lua"); }
  } planted(a);
  Play p(a, rule, trace);
  p.monster(jerry_beans, 0, 0);
  p.backrow(arm_shield, 0, 0);
  p.monster(blue_eyes, 1);
  int in5 = 0, in6 = 0;
  p.hook = [&](const Event& e) {
    if (e.kind == MSG_SELECT_CHAIN && Play::listed(e.cards, arm_shield) && !p.battles.empty() && p.d.phase() == PHASE_DAMAGE)
      ++(substep6_started(p) ? in6 : in5);
    return false;
  };
  p.end();
  p.battle();
  p.attack(blue_eyes, jerry_beans);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && in6 > 0, "No battle, or the planted Trap was never offered after damage calculation");
  observed("Planted free-chain Trap offered in sub-step 5 " + std::to_string(in5) + " times, from sub-step 6 on " + std::to_string(in6) + " times");
  expect_rule(in5 == 0, "Damage Step sub-step 5: a free-chain effect cannot start a Chain");
}

// Turn 1. Player 0 activates Trap Dustshoot; player 1 chains Reckless Greed and draws Watapon, whose effect is
// triggered in the hand. Trap Dustshoot then shuffles Watapon into the Deck, and its effect must not activate there.
inline void watapon_shuffled_back(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.backrow(dustshoot, 0, 0);
  for (int i = 0; i < 4; ++i) p.hand(shrink, 1);
  p.backrow(reckless_greed, 1, 0);
  p.deck(watapon, 1);
  p.deck(shrink, 1);
  p.accept(watapon);
  p.chain(watapon);
  p.chain_when(reckless_greed, [&p] { return p.activated(dustshoot); });
  p.activate(dustshoot);
  p.check(noop);
  p.start();
  setup(p.activated(dustshoot) && p.activated(reckless_greed) && !p.draws.empty() && p.moved(watapon, LOCATION_DECK, LOCATION_HAND),
        "Watapon was not drawn by Reckless Greed and shuffled back by Trap Dustshoot");
  observed("Watapon offered " + yn(p.offered(watapon)) + ", activated " + yn(p.activated(watapon)) + ", in the Deck " + yn(p.zone_has(1, LOCATION_DECK, watapon)) + ";" + p.chain_text());
  expect_rule(!p.offered(watapon) && !p.activated(watapon) && p.zone_has(1, LOCATION_DECK, watapon),
              "A card shuffled into the Deck does not activate an effect that was triggered in the hand");
}

// Red Dragon Archfiend attacks a Set Marshmallon in turn 2. Archfiend's effect destroys it in sub-step 5; its
// damage after damage calculation is still inflicted.
inline void rda_marshmallon(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.set_monster(marshmallon, 0, 0);
  p.monster(red_dragon_archfiend, 1);
  p.end();
  p.battle();
  p.attack(red_dragon_archfiend, marshmallon);
  p.check(noop);
  p.start();
  setup(!p.battles.empty() && p.activated(red_dragon_archfiend), "No battle, or Red Dragon Archfiend's effect did not activate");
  observed("Chains:" + p.chain_text() + "; attacker's LP " + std::to_string(p.d.lp(1)) + "; Marshmallon in the GY " + yn(p.zone_has(0, LOCATION_GRAVE, marshmallon)));
  expect_rule(links_are(p, {{1, red_dragon_archfiend}, {1, marshmallon}}) && p.d.lp(1) == 7000 && p.zone_has(0, LOCATION_GRAVE, marshmallon),
              "Marshmallon ruling: destroyed by Red Dragon Archfiend's effect in sub-step 5, it still inflicts 1000 after damage calculation");
}

// Marshmallon taken off the field before damage calculation inflicts nothing: the attack is cancelled, so the
// "after damage calculation" event is never raised. This holds with or without the override's condition.
inline void ehren_marshmallon(ConfAssets& a, int rule, bool trace) {
  Play p(a, rule, trace);
  p.set_monster(marshmallon, 0, 0);
  p.monster(ehren, 1);
  p.end();
  p.battle();
  p.attack(ehren, marshmallon);
  p.check(noop);
  p.start();
  setup(p.activated(ehren) && p.moved(marshmallon, LOCATION_DECK, LOCATION_MZONE), "Ehren did not shuffle Marshmallon into the Deck");
  observed("Marshmallon activated " + yn(p.activated(marshmallon)) + "; attacker's LP " + std::to_string(p.d.lp(1)) + ";" + p.chain_text());
  expect_rule(!p.activated(marshmallon) && p.d.lp(1) == 8000,
              "Marshmallon shuffled into the Deck before damage calculation inflicts no damage: there was no damage calculation");
}

inline void register_ruling_tests(Registry& r, ConfAssets& a, bool t) {
  r.both("301", "LADD SEQUENTIAL ALL CARDS", "All your cards are destroyed, then the target is revived.", [&a, t](int o, bool) { ladd_sequential(a, o, t); });
  r.both("302", "JUDGMENT DRAGON PHASE RETRY", "Reactivates after LADD negation until it mills.", [&a, t](int o, bool h) { phase_retry(a, o, h, t, judgment_dragon, false, 4); });
  r.both("303", "ASURA PRIEST PHASE RETRY", "Reactivates after LADD negation until it returns.", [&a, t](int o, bool h) { phase_retry(a, o, h, t, asura_priest, true, 0); });
  r.both("304A", "NECROVALLEY AND REKINDLING", "Rekindling does not target, so it is not negated.", [&a, t](int o, bool) { necrovalley_no_target(a, o, t, rekindling, flamvell_firedog, false); });
  r.both("304B", "NECROVALLEY AND REDMD", "REDMD does not target, so it is not negated.", [&a, t](int o, bool) { necrovalley_no_target(a, o, t, redmd, blue_eyes, true); });
  r.both("305", "SWAP FROG SAME COPY", "The same Swap Frog cannot use its effect twice.", [&a, t](int o, bool h) { swap_same_copy(a, o, h, t); });
  r.both("306A", "HERALD AT START OF DAMAGE STEP", "Herald can respond to Catastor.", [&a, t](int o, bool) { herald_before_calculation(a, o, t, true); });
  r.both("306B", "HERALD BEFORE DAMAGE CALCULATION", "Herald can respond to Honest.", [&a, t](int o, bool) { herald_before_calculation(a, o, t, false); });
  r.both("307", "MAUSOLEUM USES THE NORMAL SUMMON", "No further Normal Summon or Set this turn.", [&a, t](int o, bool h) { mausoleum_uses_normal(a, o, h, t); });
  r.both("308", "HEAVY STORM ON EQUIPPED UNION", "My Body is not available.", [&a, t](int o, bool) { storm_equipped_union(a, o, t); });
  r.both("309", "COLOSSAL FIGHTER ARMORY ARM OTK", "Three attacks win the duel.", [&a, t](int o, bool) { armory_otk(a, o, t); });

  r.both("401", "STARDUST IN THE DAMAGE STEP", "Stardust can negate Ryko's Flip Effect.", [&a, t](int o, bool) { stardust_in_damage_step(a, o, t); });
  r.both("402A", "STARDUST VERSUS DECK DEVASTATION VIRUS", "Stardust can respond.", [&a, t](int o, bool) { ddv_response(a, o, t, stardust, true, true, true); });
  r.both("402B", "MY BODY VERSUS VIRUS, FACE-UP", "My Body can respond.", [&a, t](int o, bool) { ddv_response(a, o, t, my_body, false, true, true); });
  r.both("402C", "MY BODY VERSUS VIRUS, FACE-DOWN", "My Body cannot respond.", [&a, t](int o, bool) { ddv_response(a, o, t, my_body, false, false, false); });
  r.both("403A", "STARDUST VERSUS OPPRESSION ON A SUMMON", "Stardust cannot respond.", [&a, t](int o, bool) { stardust_oppression(a, o, t, true); });
  r.both("403B", "STARDUST VERSUS OPPRESSION ON CALL", "Stardust can respond.", [&a, t](int o, bool) { stardust_oppression(a, o, t, false); });
  r.both("404A", "STARDUST REVIVES AFTER RESOLVING", "Stardust returns during the End Phase.", [&a, t](int o, bool) { stardust_revival_needs_resolution(a, o, t, false); });
  r.both("404B", "STARDUST DOES NOT REVIVE IF NEGATED", "No revival when (1) was negated.", [&a, t](int o, bool) { stardust_revival_needs_resolution(a, o, t, true); });
  r.both("405", "BLACK ROSE ON A SET FLIP MONSTER", "Ryko flips, activates and has 0 ATK.", [&a, t](int o, bool) { rose_flip(a, o, t); });
  r.both("406", "BRIONAC UNDER MACRO COSMOS", "Brionac cannot be activated.", [&a, t](int o, bool) { brionac_macro(a, o, t); });
  r.both("407A", "CATASTOR ATTACKS FACE-DOWN", "Catastor does not activate.", [&a, t](int o, bool) { catastor_case(a, o, t, 0); });
  r.both("407B", "CATASTOR ATTACKS FACE-UP NON-DARK", "Catastor activates.", [&a, t](int o, bool) { catastor_case(a, o, t, 1); });
  r.both("407C", "CATASTOR ATTACKS LADD", "Catastor activates.", [&a, t](int o, bool) { catastor_case(a, o, t, 2); });
  r.both("408", "GOYO EQUAL ATK", "Goyo does not activate.", [&a, t](int o, bool) { goyo_equal_atk(a, o, t); });
  r.both("409", "GOYO REMOVED BY RYKO", "Goyo does not activate.", [&a, t](int o, bool) { goyo_ryko(a, o, t); });
  r.both("411", "GALE LOCKS HALVED ATK", "Stays 2000 after Axe is destroyed.", [&a, t](int o, bool) { gale_locks_atk(a, o, t); });
  r.both("412", "TORRENTIAL IN THE DAMAGE STEP", "Torrential is not offered.", [&a, t](int o, bool) { torrential_in_damage(a, o, t); });
  r.both("414", "BRAIN CONTROL WITH FULL ZONES", "Brain Control is not offered.", [&a, t](int o, bool) { brain_full_zones(a, o, t); });
  r.both("415", "GORZ AFTER CAIUS BURN", "Gorz is available.", [&a, t](int o, bool) { gorz_after_caius(a, o, t); });
  r.both("416", "GORZ WHEN A MONSTER BATTLED", "Gorz is not available.", [&a, t](int o, bool) { gorz_not_direct(a, o, t); });
  r.both("417", "GORZ THEN TRAGOEDIA", "Tragoedia cannot chain to Gorz.", [&a, t](int o, bool) { gorz_tragoedia(a, o, t); });
  r.both("418", "GORZ TOKEN WINDOW", "No Oppression or Torrential in the Damage Step.", [&a, t](int o, bool) { gorz_token_window(a, o, t); });
  r.both("420", "CHIMERATECH FACE-DOWN MATERIALS", "Chimeratech can be Summoned.", [&a, t](int o, bool) { chimeratech_facedown(a, o, t); });
  r.both("421", "CHIMERATECH UNDER SKILL DRAIN", "ATK stays 0 after Drain leaves.", [&a, t](int o, bool) { chimeratech_drain(a, o, t); });
  r.both("422", "DIMENSIONAL PRISON WITH BOOK OF MOON", "The monster is not removed.", [&a, t](int o, bool) { prison_book(a, o, t); });
  r.both("424", "BOTTOMLESS AFTER CL2 SUMMON ONLY", "Bottomless is not offered.", [&a, t](int o, bool) { bottomless_chain_summon(a, o, t, false); });
  r.both("423", "TORRENTIAL AFTER CL2 SPECIAL SUMMON", "Torrential is not offered.", [&a, t](int o, bool) { torrential_after_cl2_special(a, o, t); });
  r.both("425", "BOTTOMLESS AFTER CL1 AND CL2 SUMMONS", "Bottomless hits the CL1 monster only.", [&a, t](int o, bool) { bottomless_chain_summon(a, o, t, true); });
  r.both("426", "DARK ARMED AND CALL OF THE HAUNTED", "Dark Armed is not a legal target.", [&a, t](int o, bool) { dad_call(a, o, t); });
  r.both("427", "DARK ARMED REPEATED", "Two activations in a turn.", [&a, t](int o, bool) { dad_repeat(a, o, t); });
  r.both("431", "SOLEMN JUDGMENT ROUNDING", "7001 LP becomes 3501.", [&a, t](int o, bool) { solemn_rounding(a, o, t); });
  r.both("432A", "DUST TORNADO TARGET ACTIVATED", "Target destroyed; you may Set.", [&a, t](int o, bool) { dust_tornado_set(a, o, t, true); });
  r.both("432B", "DUST TORNADO TARGET DESTROYED FIRST", "You cannot Set.", [&a, t](int o, bool) { dust_tornado_set(a, o, t, false); });
  r.both("433", "DARK END FLIPPED IN RESPONSE", "Target is not sent to the Graveyard.", [&a, t](int o, bool) { dark_end_book(a, o, t); });
  r.both("435", "OPPRESSION VERSUS DEBRIS DRAGON", "Oppression can respond.", [&a, t](int o, bool) { oppression_debris(a, o, t); });
  r.both("437", "NECRO GARDNA NEXT ATTACK", "The next attack is negated.", [&a, t](int o, bool) { gardna_next_attack(a, o, t, 1); });
  r.both("438", "TWO NECRO GARDNAS", "Only the next attack is negated.", [&a, t](int o, bool) { gardna_next_attack(a, o, t, 2); });
  r.both("439A", "CARD TROOPER DESTROYED FACE-DOWN", "Trooper activates.", [&a, t](int o, bool) { trooper_destroyed(a, o, t, true, false); });
  r.both("439B", "CARD TROOPER UNDER OPPONENT'S CONTROL", "Trooper does not activate.", [&a, t](int o, bool) { trooper_destroyed(a, o, t, false, true); });
  r.both("441A", "CAIUS BANISHES PLAGUESPREADER", "No damage.", [&a, t](int o, bool) { plague_case(a, o, t, 0); });
  r.both("441B", "PLAGUESPREADER FLIPPED THEN DESTROYED", "Goes to the Graveyard.", [&a, t](int o, bool) { plague_case(a, o, t, 1); });
  r.both("441C", "PLAGUESPREADER UNDER NECROVALLEY", "Not negated.", [&a, t](int o, bool) { plague_case(a, o, t, 2); });
  r.both("446", "CAIUS WITH BOTTOMLESS CHAINED", "Bottomless chains; target still banished.", [&a, t](int o, bool) { caius_bottomless(a, o, t); });
  r.both("447", "CAIUS BANISHES BATTLE FADER", "No damage.", [&a, t](int o, bool) { fader_caius(a, o, t); });
  r.both("448", "RYKO MILLS LAST", "Destroyed Dupe misses timing; milled Peten can activate.", [&a, t](int o, bool) { ryko_miss_timing(a, o, t); });
  r.both("449A", "PULLING THE RUG AFTER IGNITION PRIORITY", "Pulling the Rug is not offered.", [&a, t](int o, bool h) { rug_ignition(a, o, h, t, true); });
  r.both("449B", "PULLING THE RUG ON A SUMMON TRIGGER", "Pulling the Rug is offered.", [&a, t](int o, bool h) { rug_ignition(a, o, h, t, false); });
  r.both("450", "SIROCCO IN MAIN PHASE 2", "Not offered.", [&a, t](int o, bool) { sirocco_case(a, o, t, 0); });
  r.both("451", "SIROCCO LOCKS OTHER ATTACKS", "Bora cannot attack.", [&a, t](int o, bool) { sirocco_case(a, o, t, 1); });
  r.both("452", "SIROCCO NEGATED", "Bora can attack.", [&a, t](int o, bool) { sirocco_case(a, o, t, 3); });
  r.both("455", "VAYU TARGET BANISHED BY CROW", "Vayu stays; no Summon.", [&a, t](int o, bool) { vayu_crow(a, o, t); });
  r.both("456", "VAYU SUMMON CANNOT BE REVIVED", "Call has no legal target.", [&a, t](int o, bool) { vayu_no_revival(a, o, t); });
  r.both("460A", "PLAGUESPREADER GY IGNITION PRIORITY", "Can be CL1 in the Summon window.", [&a, t](int o, bool h) { gy_ignition_window(a, o, h, t, false); });
  r.both("460B", "VAYU GY IGNITION PRIORITY", "Can be CL1 in the Summon window.", [&a, t](int o, bool h) { gy_ignition_window(a, o, h, t, true); });
  r.both("460C", "GY IGNITION PRIORITY DECLINED", "Bottomless offered; idle still offers it.", [&a, t](int o, bool h) { gy_ignition_declined(a, o, h, t); });
  r.both("460D", "HAND IGNITION PRIORITY", "Can be CL1 in the Summon window.", [&a, t](int o, bool h) { hand_ignition_window(a, o, h, t); });
  r.both("460E", "BLACK GARDEN REMOVES GY PRIORITY", "Garden is CL1; Plaguespreader is not offered.", [&a, t](int o, bool) { garden_strips_gy_priority(a, o, t); });
  r.both("460F", "SPELL IGNITION-LIKE HAS NO PRIORITY", "Not offered.", [&a, t](int o, bool) { spell_ignition_not_priority(a, o, t); });
  r.both("459", "BOOK OF MOON RESETS ONCE PER TURN", "Dark End's effect is offered again.", [&a, t](int o, bool) { book_resets_once_per_turn(a, o, t); });

  r.both("500A", "SET OPPRESSION VERSUS CYBER DRAGON", "Flipped and used; the Summon is negated.", [&a, t](int o, bool) { oppression_set_summon(a, o, t, false); });
  r.both("500B", "SET OPPRESSION VERSUS A SYNCHRO SUMMON", "Flipped and used; the Summon is negated.", [&a, t](int o, bool) { oppression_set_summon(a, o, t, true); });
  r.both("500C", "SET OPPRESSION VERSUS CALL OF THE HAUNTED", "Flipped and used at once.", [&a, t](int o, bool) { oppression_set_effect(a, o, t); });
  r.both("500D", "OPPRESSION FLIPPED WITHOUT ITS EFFECT", "Not usable later in that Chain.", [&a, t](int o, bool) { oppression_flipped_unused(a, o, t); });
  r.both("501A", "OPPRESSION VERSUS FUTURE FUSION ACTIVATION", "Oppression chains and negates.", [&a, t](int o, bool) { ff_oppression(a, o, t, false); });
  r.both("501B", "OPPRESSION VERSUS FUTURE FUSION SUMMON", "Oppression is not offered.", [&a, t](int o, bool) { ff_oppression(a, o, t, true); });
  r.both("501C", "DRAGO STOPS FUTURE FUSION FOR LIGHT", "Future Fusion is not offered.", [&a, t](int o, bool) { ff_drago(a, o, t, false); });
  r.both("501D", "DRAGO LIMITS FUTURE FUSION REVEALS", "Only the WIND Fusion is revealed.", [&a, t](int o, bool) { ff_drago(a, o, t, true); });
  r.both("501E", "OVERDRAGON BY FUTURE FUSION WITH PHOENIX", "Overdragon stays.", [&a, t](int o, bool) { ff_overdragon_phoenix(a, o, t); });
  r.both("502A", "VIRUS AND TRAGOEDIA IN HAND", "Tragoedia is destroyed.", [&a, t](int o, bool) { ddv_question_atk(a, o, t, 0); });
  r.both("502B", "VIRUS AND TRAGOEDIA DRAWN", "Both Tragoedias are destroyed.", [&a, t](int o, bool) { ddv_question_atk(a, o, t, 1); });
  r.both("502C", "VIRUS AND FACE-DOWN TRAGOEDIA", "Tragoedia is destroyed.", [&a, t](int o, bool) { ddv_question_atk(a, o, t, 2); });
  r.both("503A", "DIMENSIONAL PRISON WITH FIENDISH CHAIN", "The attacker is banished.", [&a, t](int o, bool) { prison_chained(a, o, t, false); });
  r.both("503B", "DIMENSIONAL PRISON WITH NEGATE ATTACK", "The attacker stays.", [&a, t](int o, bool) { prison_chained(a, o, t, true); });
  r.both("504A", "SHRINK ON CHIMERATECH", "0 at once and after.", [&a, t](int o, bool) { shrink_case(a, o, t, 0); });
  r.both("504B", "TWO SHRINKS", "950, not 475.", [&a, t](int o, bool) { shrink_case(a, o, t, 1); });
  r.both("504C", "SHRINK ON OVERDRAGON", "0.", [&a, t](int o, bool) { shrink_case(a, o, t, 2); });
  r.both("504D", "SHRINK ON TRAGOEDIA", "Keeps its gain.", [&a, t](int o, bool) { shrink_case(a, o, t, 3); });
  r.both("500E", "SET OPPRESSION IN THE DAMAGE STEP", "Not offered against Gorz.", [&a, t](int o, bool) { oppression_refused(a, o, t, 0); });
  r.both("500F", "SET OPPRESSION AGAINST A NORMAL SUMMON", "Not offered in the window.", [&a, t](int o, bool) { oppression_refused(a, o, t, 1); });
  r.both("500G", "SET OPPRESSION AGAINST A FLIP SUMMON", "Not offered in the window.", [&a, t](int o, bool) { oppression_refused(a, o, t, 2); });
  r.both("503C", "DIMENSIONAL PRISON AND ENEMY CONTROLLER", "The attacker changed control; not banished.", [&a, t](int o, bool) { prison_control(a, o, t); });
  r.both("505C", "STRATOS DESTROYS 1 OF 2", "One Waboku stays.", [&a, t](int o, bool) { stratos_partial(a, o, t); });
  r.both("507C", "AFD FLIPPED DOWN AND UP", "Its effect is offered again.", [&a, t](int o, bool) { afd_flip(a, o, t); });
  r.both("510C", "HAMSTER ANSWERED NO", "Activated; nothing Summoned.", [&a, t](int o, bool) { hamster_case(a, o, t, true, false); });
  r.both("511B", "ICARUS AND SOUL EXCHANGE TARGET FACE-DOWN", "Icarus is not offered.", [&a, t](int o, bool) { icarus_soul(a, o, t, false); });
  r.both("511C", "ICARUS WITH OWN FACE-DOWN WINGED BEAST", "Icarus is offered.", [&a, t](int o, bool) { icarus_soul(a, o, t, true); });
  r.both("514A", "SHRINK ON LAQUARI", "900 while Shrink applies.", [&a, t](int o, bool) { shrink_laquari(a, o, t, 0); });
  r.both("514B", "LAQUARI AFTER SHRINK ENDS", "2100 after the End Phase.", [&a, t](int o, bool) { shrink_laquari(a, o, t, 1); });
  r.both("514C", "LAQUARI SUMMONED AGAIN AFTER SHRINK", "2100 on a new Gladiator Beast Summon.", [&a, t](int o, bool) { shrink_laquari(a, o, t, 2); });
  r.both("505A", "STARDUST VERSUS STRATOS DESTROY", "Stardust is not offered.", [&a, t](int o, bool) { stratos_destroy(a, o, t, true); });
  r.both("505B", "STRATOS DESTROYS ZERO", "Waboku stays.", [&a, t](int o, bool) { stratos_destroy(a, o, t, false); });
  r.both("506", "ARMORY ARM FIELD ATK", "1800 burn for Tragoedia.", [&a, t](int o, bool) { armory_field_atk(a, o, t); });
  r.both("507A", "AFD AFTER A NEW SUMMON", "Its effect is offered again.", [&a, t](int o, bool) { afd_case(a, o, t, true); });
  r.both("507B", "AFD SEARCHES THE SAME FIELD SPELL", "Gaia Power is added.", [&a, t](int o, bool) { afd_case(a, o, t, false); });
  r.both("508", "FLIP FLOP FROG RETURNS OWN MONSTER", "Bazoo returns.", [&a, t](int o, bool) { flip_flop_own(a, o, t); });
  r.both("509A", "CHARGE WITH 3 CARDS IN DECK", "Not offered.", [&a, t](int o, bool) { charge_deck_size(a, o, t, 3); });
  r.both("509B", "CHARGE WITH 4 CARDS IN DECK", "Offered.", [&a, t](int o, bool) { charge_deck_size(a, o, t, 4); });
  r.both("510A", "HAMSTER WITH NO BEAST", "The Flip Effect activates.", [&a, t](int o, bool) { hamster_case(a, o, t, false); });
  r.both("510B", "HAMSTER CHOOSES AT RESOLUTION", "Momonga is Set.", [&a, t](int o, bool) { hamster_case(a, o, t, true); });
  r.both("511", "SOUL EXCHANGE TARGET FLIPPED FACE-DOWN", "It can be Tributed.", [&a, t](int o, bool) { soul_exchange_facedown(a, o, t); });
  r.both("512A", "REJUVENATION AND SOUL EXCHANGE", "1 card drawn.", [&a, t](int o, bool) { rejuvenation_case(a, o, t, true); });
  r.both("512B", "REJUVENATION AND CARD DESTRUCTION", "1 extra card drawn.", [&a, t](int o, bool) { rejuvenation_case(a, o, t, false); });
  r.both("513A", "OFFERING CHAINED TO ITSELF", "Offered with 1 monster in hand.", [&a, t](int o, bool) { offering_chain(a, o, t, false); });
  r.both("513B", "OFFERING FLIPPED AND USED", "Not offered again in that Chain.", [&a, t](int o, bool) { offering_chain(a, o, t, true); });

  r.both("550A", "BESTIARI TAG-OUT UNDER SKILL DRAIN", "Activates and Summons Laquari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, gb_bestiari, gb_laquari, true); });
  r.both("550B", "LAQUARI TAG-OUT UNDER SKILL DRAIN", "Activates and Summons Bestiari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, gb_laquari, gb_bestiari, true); });
  r.both("550C", "BESTIARI TAG-OUT WITHOUT SKILL DRAIN", "Activates and Summons Laquari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, gb_bestiari, gb_laquari, false); });
  r.both("550D", "EQUESTE TAG-OUT UNDER SKILL DRAIN", "Activates and Summons Laquari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, 57731460, gb_laquari, true); });
  r.both("550E", "MURMILLO TAG-OUT UNDER SKILL DRAIN", "Activates and Summons Laquari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, 5975022, gb_laquari, true); });
  r.both("550F", "RETIARI TAG-OUT UNDER SKILL DRAIN", "Activates and Summons Laquari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, 612115, gb_laquari, true); });
  r.both("550G", "SAMNITE TAG-OUT UNDER SKILL DRAIN", "Activates and Summons Laquari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, 2619149, gb_laquari, true); });
  r.both("550H", "DARIUS TAG-OUT UNDER SKILL DRAIN", "Activates and Summons Laquari.", [&a, t](int o, bool) { gb_tagout_drain(a, o, t, gb_darius, gb_laquari, true); });
  r.both("551A", "DARIUS REVIVES, NOTHING RESPONDS", "The revived monster is negated.", [&a, t](int o, bool) { darius_case(a, o, t, 0); });
  r.both("551B", "DARIUS FLIPPED IN RESPONSE", "The revived monster is not negated.", [&a, t](int o, bool) { darius_case(a, o, t, 1); });
  r.both("551C", "DARIUS BOUNCED IN RESPONSE", "The revived monster is not negated.", [&a, t](int o, bool) { darius_case(a, o, t, 2); });
  r.both("551D", "DARIUS FLIPPED LATER", "The revived monster is no longer negated.", [&a, t](int o, bool) { darius_case(a, o, t, 3); });
  r.both("551E", "DARIUS BANISHED BY BOTTOMLESS IN RESPONSE", "The revived monster stays negated.", [&a, t](int o, bool) { darius_case(a, o, t, 4); });
  r.both("551F", "DARIUS RETURNED TO THE HAND LATER", "The revived monster is shuffled into the Deck.", [&a, t](int o, bool) { darius_case(a, o, t, 5); });
  r.both("551G", "DARIUS DESTROYED AND BANISHED, NOT BY BOTTOMLESS", "The revived monster is not negated.", [&a, t](int o, bool) { darius_case(a, o, t, 6); });
  r.both("552A", "SECUTOR ACTIVATION NEGATED", "It does not activate again.", [&a, t](int o, bool) { secutor_case(a, o, t, 0); });
  r.both("552B", "SECUTOR WITH ONE FREE ZONE", "One Summoned, one destroyed.", [&a, t](int o, bool) { secutor_case(a, o, t, 1); });
  r.both("552C", "SECUTOR WITH NO FREE ZONE", "Both destroyed.", [&a, t](int o, bool) { secutor_case(a, o, t, 2); });
  r.both("552D", "SECUTOR FLIPPED FACE-DOWN", "It does not activate.", [&a, t](int o, bool) { secutor_case(a, o, t, 3); });
  r.both("553A", "SAMNITE AFTER FORBIDDEN CHALICE", "The search is offered.", [&a, t](int o, bool) { samnite_case(a, o, t, 0); });
  r.both("553B", "SAMNITE AFTER BOOK OF MOON", "The search is not offered.", [&a, t](int o, bool) { samnite_case(a, o, t, 1); });
  r.both("553C", "LAQUARI AFTER FORBIDDEN CHALICE", "Original ATK is 2100 again.", [&a, t](int o, bool) { laquari_chalice(a, o, t); });
  r.both("554A", "HERAKLINOS FLIPPED IN RESPONSE", "MST is still negated.", [&a, t](int o, bool) { heraklinos_case(a, o, t, true); });
  r.both("554B", "HERAKLINOS NEGATES MST", "MST is negated.", [&a, t](int o, bool) { heraklinos_case(a, o, t, false); });
  r.both("555A", "KRISTYA UNDER SKILL DRAIN", "Kristya goes to the Graveyard.", [&a, t](int o, bool) { kristya_case(a, o, t, true); });
  r.both("555B", "KRISTYA WITHOUT SKILL DRAIN", "Kristya returns to the Deck.", [&a, t](int o, bool) { kristya_case(a, o, t, false); });
  r.both("556A", "INFERNAL PRODIGY BANISHED BY D.D. CROW", "Draws in the End Phase.", [&a, t](int o, bool) { prodigy_case(a, o, t, 0); });
  r.both("556B", "INFERNAL PRODIGY UNDER MACRO COSMOS", "Draws in the End Phase.", [&a, t](int o, bool) { prodigy_case(a, o, t, 1); });
  r.both("556C", "INFERNAL PRODIGY IN THE GRAVEYARD", "Draws in the End Phase.", [&a, t](int o, bool) { prodigy_case(a, o, t, 2); });
  r.both("556D", "INFERNAL PRODIGY BANISHED, THEN RETURNED TO THE GRAVEYARD", "No draw.", [&a, t](int o, bool) { prodigy_case(a, o, t, 3); });
  r.both("557A", "BECKONING LIGHT WITH D.D. CROW CHAINED", "Resolves without effect.", [&a, t](int o, bool) { beckoning_case(a, o, t, true); });
  r.both("557B", "BECKONING LIGHT UNANSWERED", "Discards and adds.", [&a, t](int o, bool) { beckoning_case(a, o, t, false); });
  r.both("558A", "ICARUS ATTACK ON GEARFRAME AND ITS MONSTER", "Both are destroyed.", [&a, t](int o, bool) { union_both_destroyed(a, o, t, true); });
  r.both("558B", "DARK HOLE ON A MONSTER EQUIPPED WITH GEARFRAME", "Gearframe is destroyed instead.", [&a, t](int o, bool) { union_both_destroyed(a, o, t, false); });
  r.both("559A", "RED DRAGON ARCHFIEND ATTACKS D.D. WARRIOR LADY", "Archfiend's effect resolves first; it is not banished.", [&a, t](int o, bool) { rda_ddwl(a, o, t, true); });
  r.both("559B", "BLUE-EYES ATTACKS D.D. WARRIOR LADY", "Both are banished.", [&a, t](int o, bool) { rda_ddwl(a, o, t, false); });
  r.both("559C", "RED DRAGON ARCHFIEND ATTACKS D.D. WARRIOR", "Archfiend's effect resolves first; it is not banished.", [&a, t](int o, bool) { rda_dd_warrior(a, o, t, true); });
  r.both("559D", "BLUE-EYES ATTACKS D.D. WARRIOR", "Both are banished.", [&a, t](int o, bool) { rda_dd_warrior(a, o, t, false); });
  r.both("560A", "KOA'KI MEIRU DRAGO DESTROYED BY BATTLE, TRAGOEDIA", "Tragoedia is Special Summoned.", [&a, t](int o, bool) { drago_tragoedia(a, o, t, true); });
  r.both("560B", "JERRY BEANS DESTROYED BY BATTLE, TRAGOEDIA", "Tragoedia is Special Summoned.", [&a, t](int o, bool) { drago_tragoedia(a, o, t, false); });
  r.both("560C", "LIGHT AND DARKNESS DRAGON DESTROYED BY BATTLE, TRAGOEDIA", "The Dragon's chained effect negates nothing; Tragoedia is Special Summoned.", [&a, t](int o, bool) { ladd_tragoedia(a, o, t); });
  r.both("561A", "EHREN SHUFFLES A SET RYKO", "Ryko's Flip Effect activates.", [&a, t](int o, bool) { ehren_flip(a, o, t, true); });
  r.both("561B", "BLUE-EYES ATTACKS A SET RYKO", "Ryko's Flip Effect activates.", [&a, t](int o, bool) { ehren_flip(a, o, t, false); });
  r.both("562A", "TRAGOEDIA SUMMONED IN SUB-STEP 5, THEN RYKO'S FLIP EFFECT", "Ryko can target the Tragoedia Summoned on that battle's damage.", [&a, t](int o, bool) { substep5_summon_is_flip_target(a, o, t); });
  r.both("563A", "TRAGOEDIA AND D.D. WARRIOR LADY AFTER ONE BATTLE", "Two Chains, Tragoedia's first.", [&a, t](int o, bool) { damage_trigger_then_ddwl(a, o, t, false); });
  r.both("563B", "AIRKNIGHT PARSHATH ATTACKS D.D. WARRIOR LADY", "Two Chains, Parshath's draw first.", [&a, t](int o, bool) { damage_trigger_then_ddwl(a, o, t, true); });
  r.both("564A", "ARCHLORD KRISTYA DESTROYED BY BATTLE, TRAGOEDIA", "Tragoedia is Special Summoned.", [&a, t](int o, bool) { kristya_tragoedia(a, o, t); });
  r.both("564B", "GORZ ON A DIRECT ATTACK", "Gorz and its token are Summoned.", [&a, t](int o, bool) { gorz_direct(a, o, t); });
  r.both("565A", "RED DRAGON ARCHFIEND ATTACKS A SET RYKO", "Archfiend's effect resolves, then Ryko's Flip Effect activates on a new Chain.", [&a, t](int o, bool) { rda_flip(a, o, t, ryko); });
  r.both("565B", "RED DRAGON ARCHFIEND ATTACKS A SET SNOWMAN EATER", "Archfiend's effect resolves, then Snowman Eater's effect activates on a new Chain.", [&a, t](int o, bool) { rda_flip(a, o, t, snowman_eater); });
  r.both("566A", "RED DRAGON ARCHFIEND ATTACKS A DEFENSE POSITION GIANT RAT", "Giant Rat does not activate.", [&a, t](int o, bool) { rda_recruiter(a, o, t, true); });
  r.both("566B", "BLUE-EYES ATTACKS A DEFENSE POSITION GIANT RAT", "Giant Rat activates.", [&a, t](int o, bool) { rda_recruiter(a, o, t, false); });
  r.both("567A", "D.D. WARRIOR LADY ATTACKS A SET RYKO", "One Chain; the Flip Effect is Chain Link 1.", [&a, t](int o, bool) { ddwl_vs_flip(a, o, t); });
  r.both("568A", "SHRINK AND DIVINE WRATH IN SUB-STEP 5", "Shrink is not offered; Divine Wrath negates Tragoedia.", [&a, t](int o, bool) { no_atk_modifier_after_calc(a, o, t, true); });
  r.both("568B", "SHRINK AND DIVINE WRATH IN SUB-STEP 6", "Shrink is not offered; Divine Wrath negates D.D. Warrior Lady.", [&a, t](int o, bool) { no_atk_modifier_after_calc(a, o, t, false); });
  r.both("569A", "ORDINARY BATTLE", "No new prompt or message.", [&a, t](int o, bool) { ordinary_battle(a, o, t, 0); });
  r.both("569B", "ORDINARY BATTLE WITH TRAGOEDIA IN THE DECK", "No new prompt or message.", [&a, t](int o, bool) { ordinary_battle(a, o, t, 1); });
  r.both("569C", "ORDINARY BATTLE WITH GORZ IN HAND", "Nothing to choose; Gorz is not Summoned.", [&a, t](int o, bool) { ordinary_battle(a, o, t, 2); });
  r.both("569D", "GORZ THAT CANNOT BE SUMMONED IS NOT SHOWN", "Both players' messages are those of the battle without it.", [&a, t](int o, bool) { silent_substep5(a, o, t, 0); });
  r.both("570A", "MAGICAL ARM SHIELD'S DAMAGE CALCULATION", "Unchanged; Tragoedia is Summoned afterwards.", [&a, t](int o, bool) { effect_damage_calculation(a, o, t); });
  r.both("570B", "RED DRAGON ARCHFIEND IN MAGICAL ARM SHIELD'S DAMAGE CALCULATION", "Archfiend's effect still activates.", [&a, t](int o, bool) { rda_effect_damage_calculation(a, o, t); });
  r.both("571A", "EHREN SHUFFLES A SET MORPHING JAR", "Both players discard and draw 5.", [&a, t](int o, bool) { ehren_flip_from_deck(a, o, t, 0); });
  r.both("571B", "EHREN SHUFFLES A SET NIGHT ASSAILANT", "Night Assailant destroys Ehren.", [&a, t](int o, bool) { ehren_flip_from_deck(a, o, t, 1); });
  r.both("571C", "EHREN SHUFFLES A SET SUPER-NIMBLE MEGA HAMSTER", "A Beast is Special Summoned from the Deck.", [&a, t](int o, bool) { ehren_flip_from_deck(a, o, t, 2); });
  r.both("571D", "EHREN SHUFFLES A SET SNOWMAN EATER", "Snowman Eater destroys Ehren.", [&a, t](int o, bool) { ehren_flip_from_deck(a, o, t, 3); });
  r.both("571E", "EHREN SHUFFLES A SET PENGUIN SOLDIER", "The optional Flip Effect is offered and returns Ehren.", [&a, t](int o, bool) { ehren_flip_from_deck(a, o, t, 4); });
  r.both("571F", "EHREN SHUFFLES A SET MONSTER ITS OWNER DOES NOT CONTROL", "The player who controlled it is offered the Flip Effect.", [&a, t](int o, bool) { ehren_flip_swapped(a, o, t); });
  r.both("572A", "TRAGOEDIA IN THE ATTACKER'S HAND IS NOT SHOWN", "Both players' messages are those of the battle without it.", [&a, t](int o, bool) { silent_substep5(a, o, t, 1); });
  r.both("572B", "TRAGOEDIA WITH NO FREE MONSTER ZONE IS NOT SHOWN", "Both players' messages are those of the battle without it.", [&a, t](int o, bool) { silent_substep5(a, o, t, 2); });
  r.both("572C", "DAMAGE CONDENSER IN HAND IS NOT SHOWN", "Both players' messages are those of the battle without it.", [&a, t](int o, bool) { silent_substep5(a, o, t, 3); });
  r.both("572D", "SET DAMAGE CONDENSER WITHOUT A DISCARD IS NOT SHOWN", "Both players' messages are those of the battle without it.", [&a, t](int o, bool) { silent_substep5(a, o, t, 4); });
  r.both("572E", "THE ATTACKER'S SET DAMAGE CONDENSER IS NOT SHOWN", "Both players' messages are those of the battle without it.", [&a, t](int o, bool) { silent_substep5(a, o, t, 5); });
  r.both("573A", "GORZ DECLINED ON A DIRECT ATTACK", "Only its holder is asked; the attacker's messages are unchanged.", [&a, t](int o, bool) { declined_substep5(a, o, t, 0); });
  r.both("573B", "SET DAMAGE CONDENSER DECLINED", "Only its holder is asked; the attacker's messages are unchanged.", [&a, t](int o, bool) { declined_substep5(a, o, t, 1); });
  r.both("574A", "DAMAGE CONDENSER ACTIVATES IN SUB-STEP 5", "Offered once, in sub-step 5; it resolves there.", [&a, t](int o, bool) { condenser_substep5(a, o, t, true); });
  r.both("574B", "DAMAGE CONDENSER IS NOT OFFERED AGAIN IN SUB-STEP 6", "Offered once, in sub-step 5.", [&a, t](int o, bool) { condenser_substep5(a, o, t, false); });
  r.both("575A", "A FREE-CHAIN EFFECT CANNOT START A CHAIN IN SUB-STEP 5", "Not offered in sub-step 5; offered in sub-step 6.", [&a, t](int o, bool) { free_chain_substep5(a, o, t); });
  r.both("576A", "WATAPON SHUFFLED BACK INTO THE DECK", "Its effect does not activate from the Deck.", [&a, t](int o, bool) { watapon_shuffled_back(a, o, t); });
  r.both("577A", "RED DRAGON ARCHFIEND ATTACKS A SET MARSHMALLON", "Archfiend destroys it in sub-step 5; Marshmallon still inflicts 1000.", [&a, t](int o, bool) { rda_marshmallon(a, o, t); });
  r.both("577B", "EHREN SHUFFLES A SET MARSHMALLON", "No damage calculation, so Marshmallon inflicts nothing.", [&a, t](int o, bool) { ehren_marshmallon(a, o, t); });
}
}  // namespace conformance
