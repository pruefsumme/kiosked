from dataclasses import dataclass


@dataclass
class CpioEntry:
    name: str
    mode: int
    ino: int = 0
    uid: int = 0
    gid: int = 0
    nlink: int = 1
    mtime: int = 0
    devmajor: int = 0
    devminor: int = 0
    rdevmajor: int = 0
    rdevminor: int = 0
    data: bytes = b""


def read_cpio(buf: bytes) -> list[CpioEntry]:
    entries: list[CpioEntry] = []
    pos = 0
    while pos < len(buf):
        if buf[pos : pos + 6] != b"070701":
            raise ValueError(f"invalid newc cpio magic at offset {pos:#x}")
        fields = [int(buf[pos + 6 + 8 * i : pos + 14 + 8 * i], 16) for i in range(13)]
        (
            ino, mode, uid, gid, nlink, mtime, filesize,
            devmajor, devminor, rdevmajor, rdevminor, namesize, _check,
        ) = fields
        name_end = pos + 110 + namesize
        name = buf[pos + 110 : name_end - 1].decode("latin1")
        data_pos = (name_end + 3) & ~3
        if name == "TRAILER!!!":
            break
        entries.append(CpioEntry(
            name=name, mode=mode, ino=ino, uid=uid, gid=gid,
            nlink=nlink, mtime=mtime,
            devmajor=devmajor, devminor=devminor,
            rdevmajor=rdevmajor, rdevminor=rdevminor,
            data=buf[data_pos : data_pos + filesize],
        ))
        pos = (data_pos + filesize + 3) & ~3
    return entries


def write_cpio(entries: list[CpioEntry]) -> bytes:
    out = bytearray()
    next_ino = max((e.ino for e in entries), default=0) + 1
    trailer = CpioEntry(name="TRAILER!!!", mode=0)

    for e in [*entries, trailer]:
        if e.name == "TRAILER!!!":
            ino = 0
        elif e.ino:
            ino = e.ino
        else:
            ino = next_ino
            next_ino += 1

        name_b = e.name.encode("latin1") + b"\x00"
        hdr = (
            f"070701{ino:08x}{e.mode:08x}{e.uid:08x}{e.gid:08x}"
            f"{e.nlink:08x}{e.mtime:08x}{len(e.data):08x}"
            f"{e.devmajor:08x}{e.devminor:08x}"
            f"{e.rdevmajor:08x}{e.rdevminor:08x}"
            f"{len(name_b):08x}{0:08x}"
        ).encode("ascii")
        out.extend(hdr)
        out.extend(name_b)
        out.extend(b"\x00" * ((-len(out)) & 3))
        out.extend(e.data)
        out.extend(b"\x00" * ((-len(out)) & 3))
    out.extend(b"\x00" * ((-len(out)) & 511))
    return bytes(out)
