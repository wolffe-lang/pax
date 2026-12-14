#!/usr/bin/env python3
# tests/mpx6-ext2-cache.d/bigelf.py — px229 (pax#849): a static x86-64 ELF of SIZE bytes (17,600,000 by default, the
# size of /usr/bin/wolf on the machine px227 measured) whose code is `exit_group(0)` and whose other bytes are one
# file-backed, read-only PT_LOAD: an image exec must read whole, as it reads a compiler's. The bytes are a SHA-256
# counter stream, so no two pages are alike and nothing about the file is sparse.
#
#   bigelf.py OUT [SIZE]     write the ELF to OUT (mode 0755)
#   bigelf.py --selftest     the headers read back as the loader reads them
import hashlib
import os
import struct
import sys

BASE = 0x400000
PAGE = 4096
CODE = bytes([0xb8, 0xe7, 0x00, 0x00, 0x00,   # mov eax, 231 (exit_group)
              0x31, 0xff,                     # xor edi, edi
              0x0f, 0x05,                     # syscall
              0xf4])                          # hlt (never reached)


def image(size):
    """The ELF's bytes: the ELF header, two program headers, the code at offset 0x1000 (PT_LOAD R+X, one page), the
    stream from offset 0x2000 to SIZE (PT_LOAD R)."""
    if size < 3 * PAGE:
        raise ValueError(f"size {size} below three pages")
    ehdr = struct.pack("<16sHHIQQQIHHHHHH",
                       b"\x7fELF\x02\x01\x01" + bytes(9),  # ELFCLASS64, little endian, EV_CURRENT, System V
                       2, 62, 1,                           # ET_EXEC, EM_X86_64, EV_CURRENT
                       BASE + PAGE,                        # e_entry: the code page
                       64, 0,                              # e_phoff, e_shoff
                       0, 64, 56, 2, 64, 0, 0)             # flags, ehsize, phentsize, phnum, shentsize, shnum, shstrndx
    code = struct.pack("<IIQQQQQQ", 1, 5, PAGE, BASE + PAGE, BASE + PAGE, PAGE, PAGE, PAGE)        # PT_LOAD R+X
    rest = size - 2 * PAGE
    data = struct.pack("<IIQQQQQQ", 1, 4, 2 * PAGE, BASE + 2 * PAGE, BASE + 2 * PAGE, rest, rest, PAGE)  # PT_LOAD R
    head = (ehdr + code + data).ljust(PAGE, b"\0") + CODE.ljust(PAGE, b"\0")
    out = bytearray(head)
    k = 0
    while len(out) < size:
        out += hashlib.sha256(b"px229-bigelf-%d" % k).digest()
        k += 1
    return bytes(out[:size])


def check(blob):
    """(entry, [(type, flags, offset, vaddr, filesz, memsz)]) as a loader reads them."""
    assert blob[:4] == b"\x7fELF" and blob[4] == 2 and blob[5] == 1
    e_type, e_machine = struct.unpack_from("<HH", blob, 16)
    assert (e_type, e_machine) == (2, 62)
    entry, phoff = struct.unpack_from("<QQ", blob, 24)
    phnum = struct.unpack_from("<H", blob, 56)[0]
    phs = []
    for i in range(phnum):
        t, f, off, va, _pa, fs, ms, al = struct.unpack_from("<IIQQQQQQ", blob, phoff + i * 56)
        assert off % al == va % al and off + fs <= len(blob)
        phs.append((t, f, off, va, fs, ms))
    return entry, phs


def selftest():
    blob = image(5 * PAGE + 123)
    entry, phs = check(blob)
    assert entry == BASE + PAGE and blob[PAGE:PAGE + len(CODE)] == CODE
    assert [p[0] for p in phs] == [1, 1] and phs[1][2] + phs[1][4] == len(blob)
    assert len(set(blob[2 * PAGE + i * PAGE:3 * PAGE + i * PAGE] for i in range(3))) == 3
    big = image(17600000)
    assert len(big) == 17600000 and check(big)[1][1][4] == 17600000 - 2 * PAGE
    print("PASS BIGELF-SELFTEST: headers as a loader reads them, entry on the code page, the stream whole")
    return 0


def main(argv):
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) not in (1, 2):
        print("usage: bigelf.py OUT [SIZE] | --selftest", file=sys.stderr)
        return 2
    size = int(argv[1]) if len(argv) == 2 else 17600000
    blob = image(size)
    check(blob)
    with open(argv[0], "wb") as f:
        f.write(blob)
    os.chmod(argv[0], 0o755)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
