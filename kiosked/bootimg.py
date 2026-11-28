from dataclasses import dataclass
import gzip
import hashlib
import io
import struct

BOOT_MAGIC = b"ANDROID!"
# Legacy MediaTek boot/recovery images prepend a 512-byte mkimage header (0x58881688)
# to both the kernel and the gzipped ramdisk; LK refuses to boot if stripped.
MTK_MAGIC = 0x58881688


def _align(size: int, page: int) -> int:
    return (size + page - 1) & ~(page - 1)


@dataclass
class BootImage:
    header_page: bytes
    page_size: int
    kernel_addr: int
    ramdisk_addr: int
    second_addr: int
    tags_addr: int
    board: str
    cmdline: str
    kernel_raw: bytes
    second_raw: bytes
    mtk_ramdisk_hdr: bytes | None
    ramdisk_cpio: bytes


def unpack_bootimg(buf: bytes) -> BootImage:
    if buf[:8] != BOOT_MAGIC:
        raise ValueError("not an ANDROID! boot image")

    (
        k_size, k_addr, r_size, r_addr, s_size, s_addr,
        tags_addr, page_size, _u1, _u2,
    ) = struct.unpack_from("<10I", buf, 8)
    board = buf[48:64].split(b"\x00", 1)[0].decode("latin1")
    cmdline = buf[64:576].split(b"\x00", 1)[0].decode("latin1")

    k_off = page_size
    r_off = k_off + _align(k_size, page_size)
    s_off = r_off + _align(r_size, page_size)

    kernel_raw = buf[k_off : k_off + k_size]
    ramdisk_raw = buf[r_off : r_off + r_size]
    second_raw = buf[s_off : s_off + s_size]

    mtk_hdr = None
    if len(ramdisk_raw) >= 512:
        magic, inner_len = struct.unpack_from("<2I", ramdisk_raw, 0)
        if magic == MTK_MAGIC:
            mtk_hdr = ramdisk_raw[:512]
            ramdisk_gz = ramdisk_raw[512 : 512 + inner_len]
        else:
            ramdisk_gz = ramdisk_raw
    else:
        ramdisk_gz = ramdisk_raw

    with gzip.open(io.BytesIO(ramdisk_gz), "rb") as gz:
        ramdisk_cpio = gz.read()

    return BootImage(
        header_page=buf[:page_size],
        page_size=page_size,
        kernel_addr=k_addr,
        ramdisk_addr=r_addr,
        second_addr=s_addr,
        tags_addr=tags_addr,
        board=board,
        cmdline=cmdline,
        kernel_raw=kernel_raw,
        second_raw=second_raw,
        mtk_ramdisk_hdr=mtk_hdr,
        ramdisk_cpio=ramdisk_cpio,
    )


def pack_bootimg(img: BootImage) -> bytes:
    gz_buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gz_buf, compresslevel=9, mtime=0) as gz:
        gz.write(img.ramdisk_cpio)
    ramdisk_gz = gz_buf.getvalue()

    if img.mtk_ramdisk_hdr is not None:
        mtk_hdr = bytearray(img.mtk_ramdisk_hdr)
        struct.pack_into("<I", mtk_hdr, 4, len(ramdisk_gz))
        ramdisk_raw = bytes(mtk_hdr) + ramdisk_gz
    else:
        ramdisk_raw = ramdisk_gz

    hdr = bytearray(img.header_page)
    struct.pack_into("<I", hdr, 8, len(img.kernel_raw))
    struct.pack_into("<I", hdr, 16, len(ramdisk_raw))
    struct.pack_into("<I", hdr, 24, len(img.second_raw))

    sha = hashlib.sha1()
    for blob in (img.kernel_raw, ramdisk_raw, img.second_raw):
        sha.update(blob)
        sha.update(struct.pack("<I", len(blob)))
    hdr[576:608] = sha.digest() + b"\x00" * 12

    out = bytearray(hdr)
    for blob in (img.kernel_raw, ramdisk_raw, img.second_raw):
        if not blob:
            continue
        out.extend(blob)
        out.extend(b"\x00" * (_align(len(blob), img.page_size) - len(blob)))
    return bytes(out)
