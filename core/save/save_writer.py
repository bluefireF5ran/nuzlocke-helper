"""Gen 3 (FRLG) Save File Writer — inject party pokemon into .sav files.

Read-only parsing stays in parse_save_binary.py. This module handles ONLY writing.
Currently targets FRLG (Gen 3). Section checksums use the pret-verified algorithm:
sum of u32 words over the data area, folded to u16.
"""
import shutil
import struct
from pathlib import Path
from .parse_save_binary import (
    SECTION_SIZE, NUM_SECTIONS, SLOT_SIZE,
    SUBSTRUCT_ORDER, CHARMAP, NATURES,
    SPECIES, MOVES,
    get_section, find_active_slot, decode_str,
)


# ── Save File Backup ─────────────────────────────────────────────────────────

def backup_save(sav_path, max_backups=3):
    """Create a rolling backup of a .sav file.

    Creates: .sav.bak (most recent), .sav.bak.1, .sav.bak.2 (oldest).
    Keeps at most max_backups copies.

    Returns the path of the newest backup file, or None if source doesn't exist.
    """
    p = Path(sav_path)
    if not p.exists():
        return None

    # Shift existing backups: .bak.1 -> .bak.2, .bak -> .bak.1
    for i in range(max_backups - 1, 0, -1):
        older = p.parent / f"{p.name}.bak.{i}"
        newer = p.parent / (f"{p.name}.bak.{i - 1}" if i > 1 else f"{p.name}.bak")
        if newer.exists():
            if older.exists():
                older.unlink()
            newer.rename(older)

    # Copy current save to .sav.bak
    bak = p.parent / f"{p.name}.bak"
    shutil.copy2(str(p), str(bak))
    return str(bak)


# ── Section Checksum ──────────────────────────────────────────────────────────

# Gen 3 section layout (4096 bytes):
#   [0x0000-0x0F7F]  Data (3968 bytes = SECTOR_DATA_SIZE)
#   [0x0F80-0x0FF3]  Padding/unused (116 bytes)
#   [0x0FF4-0x0FF5]  Section ID (u16)
#   [0x0FF6-0x0FF7]  Checksum (u16) — sum of u32 words over [0x0000-0x0F7F], folded
#   [0x0FF8-0x0FFB]  Signature 0x08012025 (u32)
#   [0x0FFC-0x0FFF]  Save counter (u32)
SECTOR_DATA_SIZE = 3968  # 0x0F80
CHECKSUM_OFFSET = 0x0FF6


def section_checksum(section_data):
    """Calculate Gen 3 section checksum per pret decompilation.

    Algorithm: sum all u32 words over SECTOR_DATA_SIZE bytes, then fold:
    result = ((sum >> 16) + sum) & 0xFFFF
    """
    total = 0
    for i in range(0, SECTOR_DATA_SIZE, 4):
        total += struct.unpack_from('<I', section_data, i)[0]
    return ((total >> 16) + total) & 0xFFFF


def update_section_checksum(section_buf):
    """Recalculate and write the checksum for a section (mutates bytearray).
    Returns the new checksum value."""
    cs = section_checksum(section_buf)
    struct.pack_into('<H', section_buf, CHECKSUM_OFFSET, cs)
    return cs


# ── Pokemon Encryption ────────────────────────────────────────────────────────

def encrypt_pokemon_for_save(pk3_bytes, pv, otid):
    """Convert unencrypted .pk3 substructs to save-format XOR-encrypted substructs.

    .pk3 layout (100 bytes):
      [0x00-0x1F]  Header (pv, otid, nickname, etc.)
      [0x20-0x4F]  Substructs unencrypted, fixed order [Growth, Attacks, EVs, Misc]
      [0x50-0x63]  Party stats (level, current HP, stats)

    Save layout (100 bytes):
      [0x00-0x1F]  Header — same
      [0x20-0x4F]  Substructs XOR-encrypted, reordered by SUBSTRUCT_ORDER[pv%24]
      [0x50-0x63]  Party stats — same

    The key insight: in the save file, substruct N is stored at the byte position
    determined by the reorder array. SUBSTRUCT_ORDER[pv%24] tells us which
    substruct ID goes at each position in the save.

    Reading (parse_save_binary.py line 292):
      for si in range(4):
          slot = order[si]       # which physical position holds substruct si
          base = offset + 32 + slot * 12
          decrypted[si] = raw[base] ^ key

    Writing (inverse):
      for si in range(4):
          slot = order[si]       # substruct si goes to physical position slot
          dest = offset + 32 + slot * 12
          raw[dest] = plaintext[si] ^ key
    """
    key = pv ^ otid
    order = SUBSTRUCT_ORDER[pv % 24]

    result = bytearray(pk3_bytes)
    sub_area = bytearray(48)

    for si in range(4):
        # In .pk3, substruct si is at 0x20 + si*12, always in fixed order
        src_base = 0x20 + si * 12
        # In save, substruct si goes to physical position order[si]
        dest_base = order[si] * 12
        # XOR encrypt each 32-bit word
        for w in range(3):
            plaintext = struct.unpack_from('<I', pk3_bytes, src_base + w * 4)[0]
            encrypted = plaintext ^ key
            struct.pack_into('<I', sub_area, dest_base + w * 4, encrypted)

    result[0x20:0x50] = sub_area
    return bytes(result)


# ── OT Info Extraction ────────────────────────────────────────────────────────

def extract_ot_info(save_data, slot_offset):
    """Extract trainer info from the base save for OT consistency on injected pokemon.

    Returns dict with: ot_tid, ot_sid, ot_name, ot_gender, ot_id_full (SID<<16|TID)
    """
    sections = get_section(save_data, slot_offset)
    s0 = sections[0]
    name = decode_str(s0[0:7])
    gender = s0[8]
    tid = struct.unpack_from('<H', s0, 0xA)[0]
    sid = struct.unpack_from('<H', s0, 0xC)[0]
    return {
        "ot_tid": tid,
        "ot_sid": sid,
        "ot_name": name,
        "ot_gender": gender,
        "ot_id_full": (sid << 16) | tid,
    }


# ── Party Injection ──────────────────────────────────────────────────────────

def _find_section(save_data, slot_offset, section_id):
    """Find the byte offset of a section within a slot by section ID."""
    for i in range(NUM_SECTIONS):
        off = slot_offset + i * SECTION_SIZE
        sid = struct.unpack_from('<H', save_data, off + 0xFF4)[0]
        if sid == section_id:
            return off
    return None


def inject_party(save_data, slot_offset, party_members):
    """Inject party pokemon into a save file.

    Args:
        save_data: raw save bytes (128KB)
        slot_offset: active slot offset (0 or SLOT_SIZE)
        party_members: list of 100-byte pokemon blobs (save-format, encrypted)

    Returns:
        Modified save as bytearray. Party count, pokemon slots, and section 1
        checksum are all updated.
    """
    result = bytearray(save_data)
    sec1_off = _find_section(result, slot_offset, 1)
    if sec1_off is None:
        raise ValueError("Section 1 not found in save slot")

    # Party count
    count = len(party_members)
    struct.pack_into('<I', result, sec1_off + 0x34, count)

    # Clear all 6 party slots (6 x 100 bytes)
    for i in range(6):
        base = sec1_off + 0x38 + i * 100
        result[base:base + 100] = b'\x00' * 100

    # Write party members
    for i, mon in enumerate(party_members[:6]):
        base = sec1_off + 0x38 + i * 100
        result[base:base + 100] = mon[:100]

    # Recalculate section 1 checksum
    section = bytearray(result[sec1_off:sec1_off + SECTION_SIZE])
    update_section_checksum(section)
    result[sec1_off:sec1_off + SECTION_SIZE] = section

    return result


# ── PC Box Clearing ──────────────────────────────────────────────────────────

# PC data spans sections 5-13 within each slot.
# Section 13 has only 2000 bytes of PC data; sections 5-12 have 3968 each.
_PC_SECTION_IDS = {5, 6, 7, 8, 9, 10, 11, 12, 13}
_PC_DATA_SIZES = {**{s: 3968 for s in range(5, 13)}, 13: 2000}


def clear_pc_boxes(save_data, slot_offset):
    """Zero out all PC box pokemon data in a save slot.
    Recalculates checksums for affected sections."""
    result = bytearray(save_data)

    for i in range(NUM_SECTIONS):
        sec_off = slot_offset + i * SECTION_SIZE
        sid = struct.unpack_from('<H', result, sec_off + 0xFF4)[0]
        if sid not in _PC_SECTION_IDS:
            continue

        data_len = _PC_DATA_SIZES[sid]
        # Zero the PC data portion
        result[sec_off:sec_off + data_len] = b'\x00' * data_len

        # Recalculate section checksum
        section = bytearray(result[sec_off:sec_off + SECTION_SIZE])
        update_section_checksum(section)
        result[sec_off:sec_off + SECTION_SIZE] = section

    return result


# ── Slot Writing ─────────────────────────────────────────────────────────────

def make_slot_a_active(save_data):
    """Ensure slot A has the highest save index so the game loads it.
    Slot A's existing section layout and data is preserved — only the
    index footer is bumped. If slot A already has the higher index, no change."""
    result = bytearray(save_data)
    idx_a = struct.unpack_from('<I', result, 0x0FFC)[0]
    idx_b = struct.unpack_from('<I', result, SLOT_SIZE + 0x0FFC)[0]
    if idx_a > idx_b:
        return result  # Slot A already active, nothing to do
    # Bump slot A's index above slot B's
    new_idx = idx_b + 1
    for i in range(NUM_SECTIONS):
        struct.pack_into('<I', result, i * SECTION_SIZE + 0x0FFC, new_idx)
    return result


# ── Full Pipeline ────────────────────────────────────────────────────────────

def inject_team_into_save(base_save_bytes, party_pk3_list):
    """Complete pipeline: inject a team into a base save.

    Modifies slot A directly (preserving its section layout) and bumps
    its save index to be the active slot. This matches how PKHeX creates
    working saves.

    Args:
        base_save_bytes: raw bytes of the base .sav file
        party_pk3_list: list of (pk3_bytes_100, party_dict) tuples.
            The PK3 bytes are expected to have been built with OT info
            matching the base save (ot_tid, ot_sid, ot_name). The encryption
            key is PV ^ OTID where OTID comes from the PK3 header itself.

    Returns:
        Modified save as bytes (128KB).
    """
    # Always modify slot A — it has the section layout the game expects
    SLOT_A = 0

    # Encrypt each PK3 using its own OTID (stored in header at offset 4)
    encrypted_mons = []
    for pk3_bytes, party_dict in party_pk3_list:
        pv = struct.unpack_from('<I', pk3_bytes, 0)[0]
        otid = struct.unpack_from('<I', pk3_bytes, 4)[0]
        enc = encrypt_pokemon_for_save(pk3_bytes, pv, otid)
        encrypted_mons.append(enc)

    result = bytearray(base_save_bytes)

    # Clear PC boxes in slot A
    result = clear_pc_boxes(result, SLOT_A)

    # Inject party into slot A
    result = inject_party(result, SLOT_A, encrypted_mons)

    # Ensure slot A has the highest save index
    result = make_slot_a_active(result)

    return bytes(result)


# ── File-Level Pipeline ──────────────────────────────────────────────────────

def inject_team_into_save_file(sav_path, party_pk3_list):
    """File-level pipeline: backup, read, inject, write.

    Args:
        sav_path: path to the .sav file on disk
        party_pk3_list: list of (pk3_bytes_100, party_dict) tuples

    Returns:
        Path to the backup file that was created.

    Raises:
        FileNotFoundError: if sav_path doesn't exist
    """
    backup_path = backup_save(sav_path)
    base_bytes = Path(sav_path).read_bytes()
    modified = inject_team_into_save(base_bytes, party_pk3_list)
    Path(sav_path).write_bytes(modified)
    return backup_path
