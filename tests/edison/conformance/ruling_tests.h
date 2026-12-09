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

inline constexpr uint32_t dd_warrior_lady = 7572887, koaki_drago = 12435193, ehren = 44178886;

// Red Dragon Archfiend (or Blue-Eyes, a control) attacks a face-up Defense Position D.D. Warrior Lady in turn 2.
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
inline void drago_tragoedia(ConfAssets& a, int rule, bool trace, bool drago) {
  Play p(a, rule, trace);
  const uint32_t defender = drago ? koaki_drago : jerry_beans;
  p.monster(defender, 0, 0);
  p.hand(tragoedia, 0);
  p.monster(blue_eyes, 1);
  p.accept(tragoedia);
  p.chain(tragoedia);
  p.end();
  p.battle();
  p.attack(blue_eyes, defender);
  p.check(noop);
  p.start();
  setup(p.zone_has(0, LOCATION_GRAVE, defender) && !p.damage.empty(), "The defender was not destroyed by battle with damage");
  observed("Tragoedia offered " + yn(p.offered(tragoedia, 0)) + ", Summoned " + yn(p.zone_has(0, LOCATION_MZONE, tragoedia)));
  if (drago) expect_rule(!p.zone_has(0, LOCATION_MZONE, tragoedia), "Koa'ki Meiru Drago ruling: destroyed by battle, it still applies until it is sent to the GY, so Tragoedia cannot be Special Summoned");
  else expect_rule(p.zone_has(0, LOCATION_MZONE, tragoedia), "Tragoedia is Special Summoned on battle damage");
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
  if (use_ehren) setup(p.activated(ehren) && p.zone_has(0, LOCATION_DECK, ryko), "Ehren did not shuffle Ryko into the Deck");
  else setup(!p.battles.empty(), "No battle");
  observed("Ryko's Flip Effect offered " + yn(p.offered(ryko, 0)) + ", activated " + yn(p.activated(ryko)) + ";" + p.chain_text());
  expect_rule(p.activated(ryko), "Ehren ruling: a Set Flip monster shuffled into the Deck still activates its Flip Effect after damage calculation");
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
  r.both("560A", "KOA'KI MEIRU DRAGO DESTROYED BY BATTLE, TRAGOEDIA", "Tragoedia cannot be Special Summoned.", [&a, t](int o, bool) { drago_tragoedia(a, o, t, true); });
  r.both("560B", "JERRY BEANS DESTROYED BY BATTLE, TRAGOEDIA", "Tragoedia is Special Summoned.", [&a, t](int o, bool) { drago_tragoedia(a, o, t, false); });
  r.both("561A", "EHREN SHUFFLES A SET RYKO", "Ryko's Flip Effect activates.", [&a, t](int o, bool) { ehren_flip(a, o, t, true); });
  r.both("561B", "BLUE-EYES ATTACKS A SET RYKO", "Ryko's Flip Effect activates.", [&a, t](int o, bool) { ehren_flip(a, o, t, false); });
}
}  // namespace conformance
