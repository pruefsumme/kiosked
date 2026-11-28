"""Build a kiosked boot splash and repack the MTK logo partition image.

logo.bin format (MTK LK logo):
  0x000  mkimage wrapper: magic 0x58881688, dsize LE u32, name "LOGO", 0x00/0xFF fill
  0x200  count LE u32, total LE u32, count * offset LE u32 (offsets relative to 0x200)
  data   each picture: raw RGB565 little-endian, zlib-compressed (wbits=15)

We replace picture 0 (the boot splash) with our own art and rebuild the table.
"""
import struct
import zlib
from pathlib import Path

SRC = Path(r"C:\Users\Bastian\.gemini\antigravity\scratch\alcatel-panel\backups\parts\logo.bin")
DST = Path(r"C:\Users\Bastian\.gemini\antigravity\scratch\alcatel-panel\work\logo-kiosked.bin")

W, H = 540, 960

# ---------------------------------------------------------------- font
FONT = {
    ' ': [0x00, 0x00, 0x00, 0x00, 0x00],
    '0': [0x3E, 0x51, 0x49, 0x45, 0x3E],
    '1': [0x00, 0x42, 0x7F, 0x40, 0x00],
    '2': [0x42, 0x61, 0x51, 0x49, 0x46],
    '3': [0x21, 0x41, 0x45, 0x4B, 0x31],
    '4': [0x18, 0x14, 0x12, 0x7F, 0x10],
    '5': [0x27, 0x45, 0x45, 0x45, 0x39],
    '6': [0x3C, 0x4A, 0x49, 0x49, 0x30],
    '7': [0x01, 0x71, 0x09, 0x05, 0x03],
    '8': [0x36, 0x49, 0x49, 0x49, 0x36],
    '9': [0x06, 0x49, 0x49, 0x29, 0x1E],
    'A': [0x7E, 0x11, 0x11, 0x11, 0x7E],
    'B': [0x7F, 0x49, 0x49, 0x49, 0x36],
    'C': [0x3E, 0x41, 0x41, 0x41, 0x22],
    'D': [0x7F, 0x41, 0x41, 0x22, 0x1C],
    'E': [0x7F, 0x49, 0x49, 0x49, 0x41],
    'F': [0x7F, 0x09, 0x09, 0x09, 0x01],
    'G': [0x3E, 0x41, 0x49, 0x49, 0x7A],
    'H': [0x7F, 0x08, 0x08, 0x08, 0x7F],
    'I': [0x00, 0x41, 0x7F, 0x41, 0x00],
    'K': [0x7F, 0x08, 0x14, 0x22, 0x41],
    'L': [0x7F, 0x40, 0x40, 0x40, 0x40],
    'M': [0x7F, 0x02, 0x0C, 0x02, 0x7F],
    'N': [0x7F, 0x04, 0x08, 0x10, 0x7F],
    'O': [0x3E, 0x41, 0x41, 0x41, 0x3E],
    'P': [0x7F, 0x09, 0x09, 0x09, 0x06],
    'R': [0x7F, 0x09, 0x19, 0x29, 0x46],
    'S': [0x46, 0x49, 0x49, 0x49, 0x31],
    'T': [0x01, 0x01, 0x7F, 0x01, 0x01],
    'U': [0x3F, 0x40, 0x40, 0x40, 0x3F],
    'V': [0x1F, 0x20, 0x40, 0x20, 0x1F],
    'W': [0x3F, 0x40, 0x38, 0x40, 0x3F],
    'X': [0x63, 0x14, 0x08, 0x14, 0x63],
    'Y': [0x07, 0x08, 0x70, 0x08, 0x07],
    'Z': [0x61, 0x51, 0x49, 0x45, 0x43],
    '-': [0x08, 0x08, 0x08, 0x08, 0x08],
    '.': [0x00, 0x60, 0x60, 0x00, 0x00],
}


def rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def mix(a, b, t, n):
    if n <= 0:
        return b
    return tuple(a[i] + (b[i] - a[i]) * t // n for i in range(3))


def build_splash():
    """540x960 RGB565: dark gradient, flip-card motif, KIOSKED wordmark."""
    top, bot = (0x19, 0x1C, 0x22), (0x0B, 0x0D, 0x10)
    px = bytearray(W * H * 2)
    for y in range(H):
        c = mix(top, bot, y, H)
        row = rgb565(*c)
        off = y * W * 2
        px[off:off + W * 2] = struct.pack("<%dH" % W, *([row] * W))

    def blit_text(s, x, y, scale, color):
        for ch in s:
            g = FONT.get(ch.upper(), FONT[' '])
            for col in range(5):
                for row in range(7):
                    if g[col] & (1 << row):
                        for sy in range(scale):
                            base = ((y + row * scale + sy) * W + x) * 2
                            for sx in range(scale):
                                struct.pack_into("<H", px, base + (col * scale + sx) * 2,
                                                 rgb565(*color))
            x += 6 * scale

    # two flip-card outlines as a motif (echoes the clock)
    card_w, card_h, gap = 150, 190, 24
    x0 = (W - 2 * card_w - gap) // 2
    y0 = 300
    for cx in (x0, x0 + card_w + gap):
        for i in range(cx, cx + card_w):
            struct.pack_into("<H", px, (y0 * W + i) * 2, rgb565(0xF6, 0xF7, 0xF9))
            struct.pack_into("<H", px, ((y0 + card_h) * W + i) * 2, rgb565(0xF6, 0xF7, 0xF9))
        for j in range(y0, y0 + card_h + 1):
            struct.pack_into("<H", px, (j * W + cx) * 2, rgb565(0xF6, 0xF7, 0xF9))
            struct.pack_into("<H", px, (j * W + cx + card_w) * 2, rgb565(0xF6, 0xF7, 0xF9))
        # hinge seam
        for i in range(cx + 4, cx + card_w - 4):
            struct.pack_into("<H", px, ((y0 + card_h // 2) * W + i) * 2, rgb565(0x9E, 0xA3, 0xAA))

    # wordmark
    text = "KIOSKED"
    scale = 8
    tw = (len(text) * 6 - 1) * scale
    blit_text(text, (W - tw) // 2, 520, scale, (0xE6, 0xED, 0xF3))

    # small subtitle
    sub = "FLIP-CLOCK KIOSK"
    s2 = 3
    tw2 = (len(sub) * 6 - 1) * s2
    blit_text(sub, (W - tw2) // 2, 610, s2, (0x8B, 0x94, 0x9E))

    return bytes(px)


def main():
    d = bytearray(SRC.read_bytes())
    count = struct.unpack_from("<I", d, 512)[0]
    total = struct.unpack_from("<I", d, 516)[0]
    offs = list(struct.unpack_from("<%dI" % count, d, 520))
    sizes = [offs[i + 1] - offs[i] for i in range(count - 1)] + [total - offs[-1]]

    splash = build_splash()
    assert len(splash) == W * H * 2
    new_pic0 = zlib.compress(splash, 9)
    print(f"new pic0: compressed {len(new_pic0)} (old {sizes[0]})")
    # sanity: must decompress back to exactly the splash
    assert zlib.decompress(new_pic0) == splash

    # rebuild: pictures 1..count-1 keep their compressed bytes, shifted.
    # Offsets are relative to 0x200 and INCLUDE the 8+4*count table prefix;
    # `total` (and the wrapper's dsize) extend to the end of the last picture.
    pics = [new_pic0] + [bytes(d[512 + offs[i]: 512 + offs[i] + sizes[i]])
                         for i in range(1, count)]

    first = 8 + 4 * count
    new_offs = [first]
    for p in pics[:-1]:
        new_offs.append(new_offs[-1] + len(p))
    new_total = new_offs[-1] + len(pics[-1])
    print(f"new total {new_total} (old {total})")

    out = bytearray()
    out += d[:512]                      # wrapper, patched below
    out += struct.pack("<I", count)
    out += struct.pack("<I", new_total)
    out += struct.pack("<%dI" % count, *new_offs)
    for p in pics:
        out += p

    # dsize in the mkimage wrapper = data size after the 512 header
    struct.pack_into("<I", out, 4, new_total)

    DST.write_bytes(bytes(out))
    print(f"wrote {DST} ({len(out)} bytes)")

    # ---- self-check: reparse with the same logic as the unpacker ----
    v = DST.read_bytes()
    assert struct.unpack_from("<I", v, 0)[0] == 0x58881688
    c2 = struct.unpack_from("<I", v, 512)[0]
    t2 = struct.unpack_from("<I", v, 516)[0]
    o2 = struct.unpack_from("<%dI" % c2, v, 520)
    ok = 0
    for i in range(c2):
        s = (o2[i + 1] - o2[i]) if i + 1 < c2 else (t2 - o2[i])
        blob = v[512 + o2[i]: 512 + o2[i] + s]
        raw = zlib.decompress(blob)
        ok += 1
        if i == 0:
            assert raw == splash, "pic0 roundtrip mismatch"
        else:
            assert raw == zlib.decompress(
                d[512 + offs[i]: 512 + offs[i] + sizes[i]]), f"pic{i} changed"
    assert t2 == new_total
    print(f"self-check OK: {ok}/{c2} pictures verify, pic0 is ours")


if __name__ == "__main__":
    main()
