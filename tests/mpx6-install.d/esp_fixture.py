"""Shrink an existing test FAT32 volume to a chosen number of free clusters."""
import struct


def limit_fat_free(image, base, keep):
    # Mark surplus free clusters bad in both FATs. Keep both FSInfo hints in
    # agreement; existing file and directory allocations are untouched.
    with image.open('r+b') as f:
        f.seek(base)
        bpb = f.read(512)
        sectors, fat_sectors = struct.unpack_from('<II', bpb, 32)
        limit = sectors - 32 - 2 * fat_sectors + 2
        f.seek(base + 32 * 512)
        fat = bytearray(f.read(fat_sectors * 512))
        free = []
        for c in range(3, limit):
            if struct.unpack_from('<I', fat, c * 4)[0] & 0xfffffff == 0:
                if len(free) < keep:
                    free.append(c)
                else:
                    struct.pack_into('<I', fat, c * 4, 0xffffff7)
        assert len(free) == keep
        f.seek(base + 32 * 512)
        f.write(fat)
        f.write(fat)
        for sector in (1, 7):
            f.seek(base + sector * 512 + 488)
            f.write(struct.pack('<II', keep, free[0] if keep else 0xffffffff))
