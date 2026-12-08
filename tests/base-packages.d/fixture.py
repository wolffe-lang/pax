"""fixture.py TABLE OUT.cpio: a small newc archive shaped like a release archive, for tests/base-packages
--selftest. Every path the table names, with synthetic bytes and the mode distribution-root gives it; the real
base passwd and group texts with the burrowd lines appended, as distribution-root appends them; the table's drops;
and members no base package carries (another program, a game under home, var, tmp), which the rows must ignore.
A path whose bytes come from the pax tree (role tree) is not an archive member, so it is left out."""
import sys

PASSWD = b'root:x:0:0:root:/:/bin/pelt\npax:x:1000:1000:pax:/home/pax:/bin/pelt\nlobo:x:990:990:lobo:/srv/lobo:/bin/false\n'
GROUP = b'root:x:0:\npax:x:1000:\nlobo:x:990:\n'
APPEND = {'etc/passwd': b'burrowd:x:989:989:burrowd:/nonexistent:/bin/false\n', 'etc/group': b'burrowd:x:989:\n'}
SETID = {'bin/su', 'bin/sudo', 'bin/passwd'}


def mode_of(path):
    if path in SETID:
        return 0o104755
    if path == 'etc/sudoers':
        return 0o100440
    if path.startswith('bin/'):
        return 0o100755
    return 0o100644


def main(table, out):
    rows = {}
    for line in open(table, encoding='utf-8').read().splitlines():
        f = line.split('\t')
        if f[0] == 'path' and f[2] == 'tree':
            continue
        if f[0] in ('path', 'drop'):
            p = f[3] if f[0] == 'path' else f[1]
            if p == 'etc/passwd':
                data = PASSWD + APPEND[p]
            elif p == 'etc/group':
                data = GROUP + APPEND[p]
            else:
                data = ('fixture bytes of %s\n' % p).encode() * 3
            rows[p] = (mode_of(p), 0, 0, data)
    rows['bin/den'] = (0o100755, 0, 0, b'not a base program\n')
    rows['home/pax/Games/pack/pack'] = (0o100755, 1000, 1000, b'a game\n')
    for d, m in (('var', 0o40755), ('var/log', 0o40755), ('tmp', 0o41777), ('home', 0o40755)):
        rows[d] = (m, 0, 0, b'')
    dirs = set()
    for p in list(rows):
        parts = p.split('/')
        for i in range(1, len(parts)):
            dirs.add('/'.join(parts[:i]))
    for d in dirs:
        rows.setdefault(d, (0o40755, 0, 0, b''))
    with open(out, 'xb') as w:
        for ino, (name, (mode, uid, gid, data)) in enumerate(sorted(rows.items()) + [('TRAILER!!!', (0, 0, 0, b''))], 1):
            enc = name.encode() + b'\0'
            fields = [ino, mode, uid, gid, 2 if mode & 0o170000 == 0o040000 else 1, 0, len(data), 0, 0, 0, 0, len(enc), 0]
            w.write(b'070701' + b''.join(b'%08x' % n for n in fields) + enc)
            w.write(b'\0' * (-w.tell() % 4))
            w.write(data)
            w.write(b'\0' * (-w.tell() % 4))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
