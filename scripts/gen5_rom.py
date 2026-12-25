"""Reads the data tables of Pokemon Black/White from a ROM (read only), for the audit and rebuild scripts."""

import struct
from functools import cached_property


def u16s(data, start=0, count=None):
    count = (len(data) - start) // 2 if count is None else count
    return list(struct.unpack_from(f"<{count}H", data, start))


def narc(data):
    """The files packed in a NARC archive."""
    if data[:4] != b"NARC":
        raise ValueError("not a NARC archive")
    pos, parts = 16, {}
    for _ in range(struct.unpack_from("<H", data, 14)[0]):
        magic, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        parts[magic] = pos
        pos += size
    table, base = parts[b"BTAF"], parts[b"GMIF"] + 8
    count, = struct.unpack_from("<H", data, table + 8)
    spans = struct.iter_unpack("<II", data[table + 12:table + 12 + 8 * count])
    return [data[base + a:base + b] for a, b in spans]


def unpack_code(data):
    """Undo the backwards LZ compression of the DS's programs."""
    if len(data) < 8:
        return data
    packed, extra = struct.unpack_from("<II", data, len(data) - 8)
    head, packed = packed >> 24, packed & 0xFFFFFF
    if not extra or packed > len(data):
        return data
    out = bytearray(data) + bytearray(extra)
    src, dst, stop = len(data) - head, len(out), len(data) - packed
    while src > stop:
        src -= 1
        flags = out[src]
        for bit in range(7, -1, -1):
            if src <= stop:
                break
            if flags >> bit & 1:
                src -= 2
                pair = out[src + 1] << 8 | out[src]
                size, back = (pair >> 12) + 3, (pair & 0xFFF) + 3
                for _ in range(size):
                    dst -= 1
                    out[dst] = out[dst + back]
            else:
                src -= 1
                dst -= 1
                out[dst] = out[src]
    return bytes(out)


def messages(data):
    """The lines of a text file; control codes are written as [code:args]."""
    sections, lines = struct.unpack_from("<HH", data)
    if not sections:
        return []
    start, = struct.unpack_from("<I", data, 12)
    out = []
    for i in range(lines):
        offset, size, _ = struct.unpack_from("<IHH", data, start + 4 + 8 * i)
        codes = u16s(data, start + offset, size)
        key, plain = codes[-1] ^ 0xFFFF if codes else 0, []
        for code in reversed(codes):
            plain.append(code ^ key)
            key = (key >> 3 | key << 13) & 0xFFFF
        out.append(_letters(plain[::-1]))
    return out


def _letters(codes):
    if codes and codes[0] == 0xF100:  # nine bits per letter
        bits = value = 0
        unpacked = []
        for code in codes[1:]:
            value |= code << bits
            bits += 16
            while bits >= 9:
                unpacked.append(value & 0x1FF)
                value >>= 9
                bits -= 9
        codes = [0xFFFF if c == 0x1FF else c for c in unpacked]
    text, i = "", 0
    while i < len(codes) and codes[i] != 0xFFFF:
        if codes[i] == 0xF000:
            args = codes[i + 3:i + 3 + codes[i + 2]]
            text += f"[{codes[i + 1]:x}:{','.join(map(str, args))}]"
            i += 3 + len(args)
            continue
        text += {0xFFFE: "\n", 0x246D: "♂", 0x246E: "♀"}.get(codes[i], chr(codes[i]))
        i += 1
    return text


class Rom:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        self.code = self.data[12:16].decode("ascii")
        self.files = self._files()

    def _files(self):
        names, _, spans, _ = struct.unpack_from("<4I", self.data, 0x40)
        out = {}

        def walk(folder, prefix):
            pos, number = struct.unpack_from("<IH", self.data, names + (folder & 0xFFF) * 8)
            pos += names
            while size := self.data[pos]:
                name = self.data[pos + 1:pos + 1 + (size & 127)].decode("latin1")
                pos += 1 + (size & 127)
                if size & 128:
                    walk(struct.unpack_from("<H", self.data, pos)[0], f"{prefix}{name}/")
                    pos += 2
                else:
                    out[prefix + name] = struct.unpack_from("<II", self.data, spans + number * 8)
                    number += 1
        walk(0xF000, "")
        return out

    def file(self, name):
        start, end = self.files[name]
        return self.data[start:end]

    def pack(self, number):
        """The archive a/x/y/z, given as one number."""
        return narc(self.file("a/" + "/".join(f"{number:03d}")))

    @cached_property
    def program(self):
        start, _, _, size = struct.unpack_from("<4I", self.data, 0x20)
        return unpack_code(self.data[start:start + size])

    def overlay(self, number):
        table, _ = struct.unpack_from("<II", self.data, 0x50)
        spans, = struct.unpack_from("<I", self.data, 0x48)
        file, = struct.unpack_from("<I", self.data, table + 32 * number + 24)
        start, end = struct.unpack_from("<II", self.data, spans + 8 * file)
        return unpack_code(self.data[start:end])

    @cached_property
    def text(self):
        return [messages(f) for f in self.pack(2)]

    @cached_property
    def story(self):
        return [messages(f) for f in self.pack(3)]
