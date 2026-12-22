# SPDX-License-Identifier: GPL-3.0
# Copyright (c) 2014-2026 William Edwards <shadowapex@gmail.com>, Benjamin Bean <superman2k5@gmail.com>
"""
Bugs of the Spyder campaign, played in the game.

Each test walks the player into what used to go wrong, with key presses.
"""

import logging
import time

import pytest

from scripts.headless_game import HeadlessGame


@pytest.fixture
def game():
    logging.disable(logging.WARNING)
    with HeadlessGame() as running:
        running.skip_intro()
        running.deadline = time.monotonic() + 120
        yield running
    logging.disable(logging.NOTSET)


def slugs(entries):
    return [entry.slug for entry in entries]


def attack(game):
    """In a battle: use the first technique on the first opponent."""
    if "Menu" not in game.states[0]:
        return False
    game.tap("a", wait=20)
    return True


@pytest.mark.parametrize(
    "fossils",
    [
        pytest.param((), id="none"),
        pytest.param(("rhincus_fossil",), id="rhincus"),
        pytest.param(("shammer_fossil",), id="shammer"),
        pytest.param(("petrified_dung",), id="dung"),
        pytest.param(("rhincus_fossil", "shammer_fossil"), id="both"),
        pytest.param(("rhincus_fossil", "petrified_dung"), id="dung_rhincus"),
        pytest.param(("shammer_fossil", "petrified_dung"), id="dung_shammer"),
        pytest.param(
            ("rhincus_fossil", "shammer_fossil", "petrified_dung"), id="all"
        ),
    ],
)
def test_fossilisator_stops_talking(game, fossils):
    """He'd say the same thing for ever: he never noted he'd said it."""
    game.choose = lambda variable, options: "no"
    game.place("spyder_greenwash_level2.tmx", (9, 18), "right")
    for fossil in fossils:
        game.act(f"add_item {fossil}")
    game.settle()
    game.talk("spyder_greenwash_selby")
    game.settle()


def test_giving_ruff_back_ends(game):
    """The boy thanked the player for ever."""
    game.act("add_monster budaye,20", "add_monster wolffsky,10")
    game.set_variables(ruff="proceed")
    game.place("spyder_dryadsgrove.tmx", (20, 34))
    game.settle()

    def give_ruff(variable, options):
        if variable == "ruff_back":
            return next(o for o in options if "wolffsky" in o)
        return "yes"

    game.choose = give_ruff
    game.talk("spyder_dryadsgrove_boy")
    game.settle(handle=lambda: pick_first_monster(game))
    assert slugs(game.player.monsters) == ["budaye"]


def pick_first_monster(game):
    """Pick the first monster that may be picked from the party."""
    menu = game.top
    if game.states[0] != "MonsterMenuState":
        return False
    game.step(30)
    for _ in range(6):
        item = menu.get_selected_item()
        if menu.is_valid_entry(item.game_object):
            break
        game.tap("down")
    game.tap("a")
    game.step(30)
    return True


def test_candy_cafe_after_the_confiscation_with_monsters_stored(game):
    game.act(
        "add_monster budaye,20",
        "add_monster dollfin,20",
        "create_kennel player,Kennel",
        "get_party_monster",
        "store_monster iid_slot_1",
    )
    game.set_variables(confiscation_candy="yes", confiscation_done="yes")
    game.place("spyder_candy_cafe.tmx", (8, 10), "up")
    game.settle()
    assert game.go((8, 8))


def test_wu_can_be_spoken_to(game):
    """She only answered a player who faced her and the tile beside her."""
    game.place("spyder_omnichannel2.tmx", (17, 10), "right")
    game.settle()
    game.talk("spyder_omnichannel_wu")
    game.settle()
    assert game.fired[("spyder_omnichannel2.tmx", "Talk Wu No")] == 1


def test_tunnel_nurse_heals_once(game):
    """She unlocked the controls without locking them: a crash."""
    game.act("add_monster budaye,20")
    game.place("spyder_tunnel.tmx", (18, 32), "left")
    game.settle()
    game.player.monsters[0].current_hp = 1
    game.talk("spyder_tunnelb_nurse")
    game.settle()
    assert game.player.monsters[0].hp_ratio == 1
    assert game.variables.get("tunnel_nurse_used") == "yes"


def test_denzel_gives_a_vivipere_for_each_morph(game):
    """He only ever noticed Vivicinder."""
    game.set_variables(flower_talkedpetshop="yes")
    morphs = ["vivicinder", "vividactil", "viviphyta"]
    game.act(*(f"add_monster {morph},20" for morph in morphs))
    game.place("spyder_flower_petshop.tmx", (8, 7), "up")
    game.settle()
    for _ in range(2):  # but only once
        game.talk("spyder_flowerpetshop_denzel")
        game.settle()
        assert slugs(game.player.monsters).count("vivipere") == 3


def test_museum_miner_wanders(game):
    """The event set someone who isn't there walking."""
    game.act("add_monster budaye,20")
    game.place("spyder_leather_museum.tmx", (12, 9), "up")
    game.settle()
    miner = game.client.get_npc("spyder_leathermuseum_davie")
    seen = set()
    for _ in range(1200):
        game.step()
        seen.add(miner.tile_pos)
    assert len(seen) > 1


def test_benden_spots_the_player(game):
    """After the battle the free controls were freed again: a crash."""
    game.act("add_monster budaye,99")
    game.settle()
    game.place("spyder_dragonscave.tmx", (5, 14), "down")
    game.settle()

    game.hold("down", 20)
    game.settle(patience=8000, handle=lambda: attack(game))
    assert game.variables.get("battle_last_result")
    assert game.free


def test_yangchen_has_taught_her_monsters(game):
    """The moves went to whoever a previous script had noted down."""
    game.act("add_monster budaye,20")
    game.settle()
    game.act("get_party_monster")
    mine = game.player.monsters[0]
    before = slugs(mine.moves.current_moves)
    game.place("spyder_dojo2.tmx", (10, 6), "up")
    game.set_variables(wanintro="yes")
    game.settle()
    game.talk("spyder_dojo_yangchen")
    for _ in range(3000):
        if "CombatState" in game.states:
            break
        game.respond()
    theirs = game.client.get_npc("spyder_dojo_yangchen").monsters
    taught = [slugs(m.moves.current_moves) for m in theirs]
    for move, known in zip(
        ["salamander", "sunburst", "oven", "magma"], taught, strict=True
    ):
        assert move in known
    assert slugs(mine.moves.current_moves) == before


def visit_catgirl(game, fossils):
    game.act(
        "add_monster budaye,40", *(f"add_monster {f},40" for f in fossils)
    )
    game.settle()
    game.place("spyder_candy_house3.tmx", (2, 5), "left")
    game.settle()


def trade_with_catgirl(game, wanted, button="a"):
    """Agree to trade, and hand over the one that's wanted."""

    def choose(variable, options):
        return next((o for o in options if o.lower() == wanted), options[0])

    def pick():
        if game.states[0] != "MonsterMenuState":
            return False
        monsters = [i.game_object for i in game.top.menu_items]
        index = next(
            i for i, m in enumerate(monsters) if m and m.slug == wanted
        )
        for _ in range(index):
            game.tap("down", wait=10)
        game.tap(button, wait=20)
        return True

    game.choose = choose
    game.interact()
    game.settle(patience=3000, handle=pick)


@pytest.mark.parametrize(
    "fossils, wanted",
    [
        pytest.param(["shammer"], "shammer", id="shammer"),
        pytest.param(["rhincus"], "rhincus", id="rhincus"),
        pytest.param(["rhincus", "shammer"], "rhincus", id="both-rhincus"),
        pytest.param(["rhincus", "shammer"], "shammer", id="both-shammer"),
    ],
)
def test_catgirl_trades(game, fossils, wanted):
    """With both of the fossils she asked, and then never traded."""
    visit_catgirl(game, fossils)
    trade_with_catgirl(game, wanted)
    assert game.variables.get("catgirl_candy_hastraded") == "yes"
    kept = [f for f in fossils if f != wanted]
    assert sorted(slugs(game.player.monsters)) == sorted(
        ["budaye", "propellercat", *kept]
    )


def test_catgirl_lets_the_player_keep_both(game):
    visit_catgirl(game, ["rhincus", "shammer"])
    game.choose = lambda variable, options: (
        "" if "yes" not in options else "yes"
    )
    game.interact()
    game.settle(patience=3000)
    assert game.free
    assert slugs(game.player.monsters) == ["budaye", "rhincus", "shammer"]
    # She asks again next time.
    trade_with_catgirl(game, "rhincus")
    assert "propellercat" in slugs(game.player.monsters)


@pytest.mark.parametrize(
    "fossils",
    [
        pytest.param(["shammer"], id="shammer"),
        pytest.param(["rhincus"], id="rhincus"),
        pytest.param(["rhincus", "shammer"], id="both"),
    ],
)
def test_catgirl_still_trades_after_a_change_of_mind(game, fossils):
    """Backing out of the party menu counted as having traded."""
    visit_catgirl(game, fossils)
    trade_with_catgirl(game, fossils[0], button="b")
    assert game.free
    assert slugs(game.player.monsters) == ["budaye", *fossils]
    trade_with_catgirl(game, fossils[0])
    assert "propellercat" in slugs(game.player.monsters)


def test_ruff_is_female(game):
    """The boy says "her", but she was male."""
    game.act("add_monster budaye,20")
    game.place("spyder_dryadsgrove.tmx", (20, 34))
    game.settle()
    for _ in range(10):  # he wanders, so he may just have walked off
        game.talk("spyder_dryadsgrove_boy")
        game.settle()
        if len(game.player.monsters) == 2:
            break
    ruff = game.player.monsters[-1]
    assert (ruff.slug, ruff.name) == ("wolffsky", "RUFF")
    assert ruff.gender == "female"


@pytest.mark.parametrize(
    "last,other,tile",
    [
        pytest.param("musa", "augustus", (12, 8), id="musa"),
        pytest.param("augustus", "musa", (3, 8), id="augustus"),
    ],
)
def test_midas_waits_for_his_turn(game, last, other, tile):
    """
    He came as soon as both of the others were beaten, while the second one
    was still speaking, and Billie on top of him: the game stood still.
    """
    game.act("add_monster budaye,100", "add_monster rockat,100")
    game.act(f"set_battle player,won,spyder_walled_{other}")
    game.settle()
    game.place("spyder_timber_walledgarden2.tmx", tile, "left")
    game.settle()
    game.hold("left" if tile[0] > 8 else "right", 16)
    game.settle(patience=30_000, handle=lambda: attack(game))
    for _ in range(600):
        if game.variables.get("walledmidas") == "yes":
            break
        game.step()
        game.settle(patience=30_000, handle=lambda: attack(game))
    assert game.variables.get("walledmidas") == "yes"
    assert game.free


@pytest.mark.parametrize(
    "beaten", [pytest.param(True, id="back"), pytest.param(False, id="first")]
)
def test_scoop_headquarters_can_be_left(game, beaten):
    """Lanth stood in the way out for good, even once he was beaten."""
    game.act("add_monster budaye,100", "add_monster rockat,100")
    if beaten:
        game.act("set_battle player,won,spyder_scoop_lanth")
    game.set_variables(timberdantewarn="yes")
    game.settle()
    # The conveyors by the door only lead in: this is the way back to it.
    game.place("spyder_scoop1.tmx", (0, 8), "up")
    game.settle()
    game.go((0, 5))  # where he starts a fight, if he hasn't yet
    game.settle(patience=30_000, handle=lambda: attack(game))
    assert game.go((0, 4))
    game.hold("left", 40)
    game.step(60)
    game.settle()
    assert game.map == "spyder_timber_town.tmx"


def visit_daycare(game, party):
    game.act(*(f"add_monster {name},10" for name in party))
    game.set_variables(seentimber="yes", introducedaycare="yes")
    game.place("spyder_paper_daycare.tmx", (3, 7), "up")
    game.settle()


def daycare_buttons(game):
    """Speak to Granny Piper, and read what her menu offers."""
    game.talk("spyder_grannypiper")
    for _ in range(30):
        if game.states[0] == "DaycareState":
            return [w.get_title() for w in game.top.menu.get_widgets()]
        if game.states[0] == "WorldState":
            break
        game.tap("a", wait=20)
    return []


def choose(game, title):
    menu = game.top.menu
    for _ in range(20):
        if menu.get_selected_widget().get_title() == title:
            break
        game.tap("down", wait=10)
    assert menu.get_selected_widget().get_title() == title
    game.tap("a", wait=60)


@pytest.mark.parametrize(
    "fainted",
    [pytest.param(False, id="healthy"), pytest.param(True, id="fainted")],
)
def test_daycare_returns_the_only_other_monster(game, fainted):
    """Granny Piper kept it until the player had found another one."""
    visit_daycare(game, ["budaye", "rockitten"])
    if fainted:
        game.player.monsters[0].current_hp = 0
    assert "Add Tuxemon" in daycare_buttons(game)
    choose(game, "Add Tuxemon")
    pick_first_monster(game)
    game.step(60)
    assert len(game.player.monsters) == 1
    left = game.player.daycare.parents[0].slug
    assert not game.player.monsters[0].is_fainted
    # The last one can't be left as well.
    assert game.states[0] == "DaycareState"
    titles = [w.get_title() for w in game.top.menu.get_widgets()]
    assert "Add Tuxemon" not in titles
    game.tap("b", wait=60)
    game.settle()

    assert "Withdraw All" in daycare_buttons(game)
    choose(game, "Withdraw All")
    game.settle()
    assert game.player.daycare.parents == []
    assert sorted(slugs(game.player.monsters)) == ["budaye", "rockitten"]
    assert left in slugs(game.player.monsters)


def test_daycare_does_not_take_an_only_monster(game):
    visit_daycare(game, ["budaye"])
    assert daycare_buttons(game) == []


def test_cotton_cafe_customers_look_around(game):
    """The event had no conditions, so it never started."""
    game.act("add_monster budaye,20")
    game.place("spyder_cotton_cafe.tmx", (8, 10), "up")
    game.settle()

    def looks(steps):
        seen = {"wilford": set(), "juliana": set()}
        for _ in range(steps):
            game.step()
            for name, facings in seen.items():
                npc = game.client.get_npc(f"spyder_cottoncafe_{name}")
                facings.add(npc.facing.value)
        return seen

    # Not before the hacker has introduced the Tuxepedia.
    assert {len(facings) for facings in looks(500).values()} == {1}
    game.talk("spyder_cottontown_hacker")
    game.settle(patience=5000)
    assert game.variables.get("visitedcottoncafe") == "yes"
    assert "app_tuxepedia" in slugs(game.player.items)
    seen = looks(900)
    assert seen["wilford"] >= {"left", "up"}
    assert seen["juliana"] >= {"down", "right"}
    # And the player can still go about their business.
    game.talk("spyder_cottoncafe_wilford")
    game.settle()
    game.go((8, 10))
