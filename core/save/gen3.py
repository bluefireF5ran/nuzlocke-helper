"""Gen 3 save file parser (FireRed/LeafGreen/Ruby/Sapphire/Emerald).

This module wraps the low-level binary parser (parse_save_binary) and
the high-level reader into a single SaveParser implementation.
"""
import struct
from core.save.base import SaveParser
from core.save.parse_save_binary import (
    find_active_slot, get_section, parse_pokemon, parse_box_pokemon,
    decode_str, parse_security_key, parse_money, parse_coins,
    parse_badges, parse_bag,
)
from core.mechanics import level_from_exp
from core.game_registry import registry


class Gen3SaveParser(SaveParser):
    """Parse Gen 3 .sav files (128KB, 2-slot format)."""

    def read_save(self, sav_path):
        """Read and parse a Gen 3 save file, returning structured game state."""
        with open(sav_path, "rb") as f:
            data = f.read()

        slot_off, _save_idx = find_active_slot(data)
        sections = get_section(data, slot_off)

        # Trainer info
        s0 = sections[0]
        trainer_name = decode_str(s0[0:7])
        gender = "Girl" if s0[8] == 1 else "Boy"
        tid = struct.unpack_from("<H", s0, 0xA)[0]
        sid = struct.unpack_from("<H", s0, 0xC)[0]
        player_otid = tid | (sid << 16)
        hours = struct.unpack_from("<H", s0, 0xE)[0]
        mins = s0[0x10]
        secs = s0[0x11]

        # Party
        s1 = sections[1]
        party_count = struct.unpack_from("<I", s1, 0x34)[0]
        party = []
        for i in range(min(party_count, 6)):
            mon = parse_pokemon(s1, 0x38 + i * 100)
            party.append(mon)

        # PC boxes
        pc_section_sizes = {5: 3968, 6: 3968, 7: 3968, 8: 3968, 9: 3968, 10: 3968, 11: 3968, 12: 3968, 13: 2000}
        pc_buffer = bytearray()
        for sid in range(5, 14):
            if sid in sections:
                pc_buffer.extend(sections[sid][:pc_section_sizes[sid]])

        species_data = registry.species()
        pc_pokemon = []
        if len(pc_buffer) >= 4:
            box_data_start = 4
            for box_num in range(14):
                for slot in range(30):
                    mon_offset = box_data_start + (box_num * 30 + slot) * 80
                    if mon_offset + 80 > len(pc_buffer):
                        break
                    mon = parse_box_pokemon(pc_buffer, mon_offset)
                    if mon and mon["species_id"] != 0 and not mon.get("is_egg"):
                        mon["box"] = box_num + 1
                        mon["level"] = level_from_exp(mon["species"], mon.get("exp", 0))
                        sp = species_data.get(mon["species"])
                        if sp and sp["abilities"]:
                            slot_idx = mon.get("ability_slot", 0)
                            mon["ability"] = sp["abilities"][min(slot_idx, len(sp["abilities"]) - 1)]
                        else:
                            mon["ability"] = ""
                        mon["from_pc"] = True
                        pc_pokemon.append(mon)

        # Money, badges, bag
        security_key = parse_security_key(sections)
        money = parse_money(sections, security_key)
        coins = parse_coins(sections, security_key)
        badge_count, badge_list = parse_badges(sections)
        bag = parse_bag(sections, security_key)

        return {
            "trainer": trainer_name,
            "gender": gender,
            "tid": tid,
            "player_otid": player_otid,
            "playtime": f"{hours}:{mins:02d}:{secs:02d}",
            "money": money,
            "coins": coins,
            "badges": badge_count,
            "badge_list": badge_list,
            "bag": bag,
            "party": party,
            "pc": pc_pokemon,
        }
