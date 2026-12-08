#!/usr/bin/env python3
"""copy.py SRC DST: copy a composed root without the installer, for tests/composed-equivalence's E2.

DST must not exist. SRC is walked by lstat in byte order, parents before children, and no link is ever followed.
Directories are made 0700 first; their modes (and, as root, owners) are applied after their contents, deepest first,
so 0555 and 1777 directories copy. Regular files are copied byte for byte (read and write: no clone, no extended
attributes, no flags), and the first name of each hard-link class (st_dev, st_ino) is copied and the others linked
to it. Symbolic links are made again from readlink, with their own mode where the system has lchmod. As root, every
entry gets SRC's owner and group before its mode, so set-ID bits survive the chown; otherwise the caller owns the
copy. Times are not copied: E2 compares none, and a root extracted from the composed archive keeps none either.
Before anything is written, an entry that is not a regular file, directory or symbolic link (a composition holds
none) refuses by name, as does an existing DST or a SRC that is not a directory.
Prints `copy: ok N entries (F files, D directories, L links, H hard links) SRC -> DST`, or `copy: refused PATH: WHY`
and exits 1.
"""
import errno
import os
import shutil
import stat
import sys

OTHER = ((stat.S_ISFIFO, 'fifo'), (stat.S_ISSOCK, 'socket'), (stat.S_ISBLK, 'block device'),
         (stat.S_ISCHR, 'character device'))


def refuse(path, why):
    print('copy: refused %s: %s' % (path, why), flush=True)
    sys.exit(1)


def walk(src):
    """Every entry under SRC as (relative path, lstat), parents before children, names in byte order."""
    out = []

    def enter(rel):
        for name in sorted(os.listdir(os.path.join(src, rel) if rel else src), key=os.fsencode):
            r = rel + '/' + name if rel else name
            if r == 'var/lib/paxage':
                continue
            st = os.lstat(os.path.join(src, r))
            out.append((r, st))
            if stat.S_ISDIR(st.st_mode):
                enter(r)
    enter('')
    return out


def link_mode(path, mode):
    """A symbolic link's own mode, where the system can set one (macOS); Linux links are always 0777."""
    if os.chmod not in os.supports_follow_symlinks:
        return
    try:
        os.chmod(path, mode, follow_symlinks=False)
    except NotImplementedError:
        pass
    except OSError as e:
        if e.errno not in (errno.EOPNOTSUPP, errno.ENOTSUP):
            raise


def main(argv):
    if len(argv) != 2:
        print('copy: usage: copy.py SRC DST')
        return 2
    src, dst = argv
    try:
        top = os.lstat(src)
    except FileNotFoundError:
        refuse(src, 'absent')
    if not stat.S_ISDIR(top.st_mode):
        refuse(src, 'not a directory')
    if os.path.lexists(dst):
        refuse(dst, 'exists')
    entries = walk(src)
    for rel, st in entries:
        for test, name in OTHER:
            if test(st.st_mode):
                refuse(rel, name)
    as_root = os.geteuid() == 0
    os.mkdir(dst, 0o700)
    first, dirs = {}, [('', top)]
    files = links = hard = 0
    for rel, st in entries:
        s, d = os.path.join(src, rel), os.path.join(dst, rel)
        if stat.S_ISDIR(st.st_mode):
            os.mkdir(d, 0o700)
            dirs.append((rel, st))
        elif stat.S_ISLNK(st.st_mode):
            os.symlink(os.readlink(s), d)
            if as_root:
                os.lchown(d, st.st_uid, st.st_gid)
            link_mode(d, stat.S_IMODE(st.st_mode))
            links += 1
        else:
            key = (st.st_dev, st.st_ino)
            if st.st_nlink > 1 and key in first:
                os.link(first[key], d)
                hard += 1
                continue
            with open(s, 'rb') as r, os.fdopen(os.open(d, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                                       0o600), 'wb') as w:
                shutil.copyfileobj(r, w, 1 << 20)
                w.flush()
                if os.fstat(w.fileno()).st_size != st.st_size:
                    refuse(rel, 'length changed while copying')
            if as_root:
                os.lchown(d, st.st_uid, st.st_gid)
            os.chmod(d, stat.S_IMODE(st.st_mode))
            if st.st_nlink > 1:
                first[key] = d
            files += 1
    for rel, st in reversed(dirs):
        d = os.path.join(dst, rel) if rel else dst
        if as_root:
            os.lchown(d, st.st_uid, st.st_gid)
        os.chmod(d, stat.S_IMODE(st.st_mode))
    print('copy: ok %d entries (%d files, %d directories, %d links, %d hard links) %s -> %s'
          % (len(entries), files, len(dirs) - 1, links, hard, src, dst))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
