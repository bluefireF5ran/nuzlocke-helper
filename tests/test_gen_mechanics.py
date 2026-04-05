"""Validation tests for GenMechanics across generations."""
from core.gen_mechanics import GenMechanics


def test_gen2():
    g = GenMechanics(2)
    # Feature flags
    assert not g.has_abilities
    assert not g.has_natures
    assert g.physical_special_split == "type"

    # Sleep: 1-7 turns in Gen 2
    assert g.sleep_turns == (1, 7)
    assert g.sleep_resets_on_switch is True

    # Spikes: 1 layer only
    assert g.spikes_max_layers == 1
    assert g.spikes_divisors == {1: 8}

    # Crit: speed-based
    # Base speed 100 => 100/512 ≈ 0.195
    rate = g.crit_rate(base_speed=100, high_crit=False)
    assert abs(rate - 100 / 512) < 0.001
    # High crit: 100/64 ≈ 1.5625 capped at 255/256
    rate_hi = g.crit_rate(base_speed=100, high_crit=True)
    assert abs(rate_hi - 255 / 256) < 0.001
    # Low speed, high crit: 30/64 ≈ 0.46875
    rate_lo = g.crit_rate(base_speed=30, high_crit=True)
    assert abs(rate_lo - 30 / 64) < 0.001

    # Stat calc (Gen 2 DV-based)
    # Typhlosion base HP=78, DV=15, stat_exp=65535, level=50
    hp = g.calc_stat(78, 15, 65535, 50, is_hp=True)
    # (78 + 15) * 2 + ceil(sqrt(65535))//4 = 186+64 = 250
    # 250 * 50 // 100 + 50 + 10 = 125 + 60 = 185
    assert hp == 185, f"Expected 185, got {hp}"

    # Atk: base=84, DV=15, stat_exp=65535, level=50
    atk = g.calc_stat(84, 15, 65535, 50, is_hp=False)
    # (84+15)*2 + 64 = 198+64 = 262
    # 262 * 50 // 100 + 5 = 131 + 5 = 136
    assert atk == 136, f"Expected 136, got {atk}"

    # Move category: type-based
    assert g.get_move_category("Normal") == "Physical"
    assert g.get_move_category("Fire") == "Special"
    assert g.get_move_category("Fighting") == "Physical"
    assert g.get_move_category("Dragon") == "Special"
    assert g.get_move_category("Ghost") == "Physical"
    assert g.get_move_category("Dark") == "Special"

    # No ability immunities in Gen 2
    assert not g.immune_to_status("poison", ["Normal"], "Immunity")
    # Type immunity still works
    assert g.immune_to_status("poison", ["Poison"], "")

    print("  Gen 2 tests PASSED")


def test_gen3():
    g = GenMechanics(3)
    # Feature flags
    assert g.has_abilities
    assert g.has_natures
    assert g.physical_special_split == "type"

    # Sleep: 1-3 turns
    assert g.sleep_turns == (1, 3)
    assert g.sleep_resets_on_switch is False

    # Spikes: 3 layers
    assert g.spikes_max_layers == 3
    assert g.spikes_divisors == {1: 8, 2: 6, 3: 4}

    # Crit: flat rates
    assert g.crit_rate(high_crit=False) == 1 / 16
    assert g.crit_rate(high_crit=True) == 1 / 8
    assert g.crit_damage_mult == 2.0

    # Stat calc (Gen 3+ formula)
    # Charizard base SpA=109, IV=31, EV=252, level=50
    spa = g.calc_stat(109, 31, 252, 50, is_hp=False, nature_mod=1.1)
    # (2*109+31+63)*50//100+5 = 312*50//100+5 = 156+5 = 161
    # 161 * 1.1 = 177
    assert spa == 177, f"Expected 177, got {spa}"

    # Ability immunities work in Gen 3
    assert g.immune_to_status("poison", ["Normal"], "Immunity")

    print("  Gen 3 tests PASSED")


def test_gen4():
    g = GenMechanics(4)
    assert g.physical_special_split == "move"
    # Per-move category when data available
    assert g.get_move_category("Normal", {"category": "Special"}) == "Special"
    # Falls back to type-based when no data
    assert g.get_move_category("Normal") == "Physical"

    print("  Gen 4 tests PASSED")


if __name__ == "__main__":
    print("Running GenMechanics validation...")
    test_gen2()
    test_gen3()
    test_gen4()
    print("ALL PASSED")
