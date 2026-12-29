#!/usr/bin/env python3
"""Reproduce the previous mount and boot-entry handling in private build trees.

Only the changed areas of each program revert. Keep every other edit and
fail if the expected source locations change. Never edit the checkout.
"""
from pathlib import Path
import shutil
import sys


def replace(text, start, end, old):
    if text.count(start) != 1:
        raise ValueError(f'expected one {start!r}')
    at = text.index(start)
    return text[:at] + old + text[text.index(end, at):]


def rescue(text):
    text = replace(text, '//! with two, `mount` needs DEVICE. Extents', '//! `fsck.ext2` refuses',
                   "//! with two, `mount` needs DEVICE. The mount is ext2's type, which PAX's\n"
                   "//! kernel mounts for an ext3 root too, its journal used (kernel/fstab);\n")
    text = replace(text, '/// Like the mount command, identify', 'fn mount(r: Rescue', '')
    text = replace(text, '    let path = dev_path(r, dev)\n    let kind = rescue_type(path)',
                   '    // # Safety: the three buffers',
                   '    if !put(0, dev_path(r, dev)) || !put(1, TARGET) || !put(2, "ext2") { return refuse("mount", "{dev}: a path too long") }\n')
    return replace(text, '    if kind == "ext4" {', '    print("pax-rescue: {dev} mounted', '')


def boot(text):
    text = replace(text, '    let title = if fs == "ext2"', '    "timeout: 5',
                   '    let title = if fs == "ext3" then "PAX ext3" else "PAX ext2 developer preview"\n')
    return replace(text, '    // Only an exact installer entry may be adopted.', '        e.base = "quiet root=',
                   '    let ext3 = installer_text(uuid, "ext3", false)\n'
                   '    if text == ext3 || text == installer_text(uuid, "ext2", false) {\n'
                   '        let fs = if text == ext3 then "ext3" else "ext2"\n')


def main(out):
    user = Path(__file__).resolve().parents[2] / 'user'
    out.mkdir(parents=True, exist_ok=False)
    for name, previous in [('pax-rescue', rescue), ('pax-boot', boot)]:
        dest = out / name
        shutil.copytree(user / name, dest)
        main = dest / 'main.lu'
        main.write_text(previous(main.read_text()))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
