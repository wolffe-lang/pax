#!/usr/bin/env python3
"""The functions of sudo, login and su that walk text, on this host, over exact bytes.

    text.py WOLF TREE WORK

TREE is a PAX checkout. The functions are taken from its user/sudo/sudo.lu,
user/login/login.lu and user/su/su.lu (and what they share, from
user/auth/chars.lu) as they are written there; only the path of the file a
function reads is changed, to a file in WORK that each row fills. No account,
policy or real host name is read. A row is the function, the bytes it is given
and the bytes it must give back.

N1 is the host name and the policy's lines (`hostname`, `trim`). A name's last
character may be two, three or four bytes, and may end at byte 64, the most
the kernel keeps. Bytes that are not UTF-8 give `pax`, as an empty name does.
N2 is the words of a command in the log (`log_word`): every byte is there, and
a control byte is written as its octal value. N3 is the words given to a shell
(`escape_words`), N4 a -p prompt (`expand_prompt`), N5 a policy list
(`split_top`), N6 a zone name and a number of minutes (`env_safe`,
`minutes_ms`). N7 is login's PATH and N8 su's, from /etc/login.defs
(`login_path`), and su's list of shells (`listed_shell`). Exit 0 when every row passed, 1 otherwise, 2 on a tool error.
"""
from pathlib import Path
import re
import subprocess
import sys

E = 'é'.encode()
EURO = '€'.encode()
WIDE = '\U00010400'.encode()
HOST = (
    ('ascii', b' desk\t\n', b'desk'),
    ('utf8-last', b'caf' + E + b'\n', b'caf' + E),
    ('utf8-first', E + b'cho\n', E + b'cho'),
    ('utf8-only', E + b'\n', E),
    ('utf8-blanks', b' \t' + E + b' \r\n', E),
    ('two-bytes-end-at-64', b'a' * 62 + E + b'\n', b'a' * 62 + E),
    ('three-bytes-end-at-64', b'a' * 61 + EURO + b'\n', b'a' * 61 + EURO),
    ('four-bytes-end-at-64', b'a' * 60 + WIDE + b'\n', b'a' * 60 + WIDE),
    ('two-bytes-end-at-65', b'a' * 63 + E + b'\n', b'a' * 63 + E),
    ('two-bytes-cut-at-64', b'a' * 63 + E[:1] + b'\n', b'pax'),
    ('four-bytes-cut-at-64', b'a' * 61 + WIDE[:3] + b'\n', b'pax'),
    ('not-utf8', b'\xff\xfe\n', b'pax'),
    ('stray-continuation', b'desk\x80\n', b'pax'),
    ('blank', b' \t\n', b'pax'),
    ('empty', b'', b'pax'),
)
ROWS = [('N1', 'hostname', *row) for row in HOST]
# The policy's lines go through the same trim, comments too.
ROWS += [
    ('N1', 'trim', 'policy-comment', b'# written by Ren' + E, b'# written by Ren' + E),
    ('N1', 'trim', 'policy-host', b'bob caf' + E + b' ', b'bob caf' + E),
    ('N2', 'log_word', 'ascii', b"a\\b'c", b"a\\\\b\\'c"),
    ('N2', 'log_word', 'utf8', b'caf' + E + b'.txt', b'caf' + E + b'.txt'),
    ('N2', 'log_word', 'utf8-first-last', E + b'x' + WIDE, E + b'x' + WIDE),
    ('N2', 'log_word', 'utf8-blank', E + b' ' + EURO, b"'" + E + b' ' + EURO + b"'"),
    ('N2', 'log_word', 'utf8-controls', E + b'\n\t' + E + b'\x7f\x1b', E + b'#012#011' + E + b'#0177#033'),
    ('N2', 'log_word', 'utf8-quote', E + b"'" + E + b'\\', E + b"\\'" + E + b'\\\\'),
    ('N3', 'escape_words', 'ascii', b'a b/c', b'a\\ b\\/c'),
    ('N3', 'escape_words', 'utf8', b'caf' + E + b'.txt', b'caf\\' + E + b'\\.txt'),
    ('N3', 'escape_words', 'utf8-wide', WIDE + b'$x', b'\\' + WIDE + b'$x'),
    ('N4', 'expand_prompt', 'ascii', b'%p %U %h %% %x', b'bob root caf' + E + b' % %x'),
    ('N4', 'expand_prompt', 'utf8', b'cl' + E + b' de %p: ', b'cl' + E + b' de bob: '),
    ('N4', 'expand_prompt', 'utf8-after-percent', b'%' + E + b'%u%', b'%' + E + b'bob%'),
    ('N5', 'split_top', 'ascii', b'/bin/a, (x,y) /bin/b', b'/bin/a| (x,y) /bin/b'),
    ('N5', 'split_top', 'utf8', b'/bin/' + E + b', "' + EURO + b',x", b', b'/bin/' + E + b'| "' + EURO + b',x"| b'),
    ('N6', 'env_safe', 'zone', b'Europe/Paris', b'true'),
    ('N6', 'env_safe', 'zone-utf8', b'Europe/' + E, b'false'),
    ('N6', 'minutes_ms', 'half', b'1.5', b'90000'),
    ('N6', 'minutes_ms', 'utf8', b'1.' + E, b'-2'),
]
DEFS = b'# r' + E + b'gl' + E + b'\nENV_SUPATH\tPATH=/sbin:/opt/' + E + b'\nENV_PATH ' + E + b'/bin:/usr/bin \n'
ROWS += [
    ('N7', 'login_path(true)', 'path-ends-in-utf8', DEFS, b'/sbin:/opt/' + E),
    ('N7', 'login_path(false)', 'path-begins-with-utf8', DEFS, E + b'/bin:/usr/bin'),
    ('N7', 'login_path(true)', 'ascii', b'ENV_SUPATH PATH=/bin\n', b'/bin'),
    ('N8', 'login_path(true)', 'path-ends-in-utf8', DEFS, b'/sbin:/opt/' + E),
    ('N8', 'login_path(false)', 'path-begins-with-utf8', DEFS, E + b'/bin:/usr/bin'),
    ('N8', 'login_path(true)', 'ascii', b'ENV_SUPATH PATH=/bin\n', b'/bin'),
    ('N8', 'listed_shell', 'utf8', b'# caf' + E + b'\n/bin/' + E + b'\n/bin/sh\n', b'true'),
    ('N8', 'listed_shell', 'ascii', b'/bin/csh\n', b'false'),
]
PATHS = {'login_path(true)': 'login_path(true)', 'login_path(false)': 'login_path(false)'}
CALLS = {
    'hostname': 'hostname()',
    'trim': 'trim(given)',
    'log_word': 'log_word(given)',
    'escape_words': 'escape_words([given])',
    'expand_prompt': 'expand_prompt(given, "bob", "root", "caf\u00e9")',
    'split_top': 'str_join("|", split_top(given, ","))',
    'env_safe': '"{env_safe("TZ", given)}"',
    'minutes_ms': '"{minutes_ms(given)}"',
}
# source, the functions taken, the files they read, the calls, the groups
PROGRAMS = (
    ('user/sudo/sudo.lu', (*CALLS, 'octal', 'str_join'), ('/proc/sys/kernel/hostname',), CALLS, ('N1', 'N2', 'N3', 'N4', 'N5', 'N6')),
    ('user/login/login.lu', ('login_path', 'trim'), ('/etc/login.defs',), PATHS, ('N7',)),
    ('user/su/su.lu', ('login_path', 'listed_shell', 'trim'), ('/etc/login.defs', '/etc/shells'),
     {**PATHS, 'listed_shell': '"{listed_shell("/bin/sh")}"'}, ('N8',)),
)
SHARED = 'user/auth/chars.lu'  # whole, when the tree has it


def taken(code, name):
    found = re.findall(r'^fn ' + name + r'\(.*?^\}\n', code, re.M | re.S)
    if len(found) == 1:
        return found[0]
    print(f'sudo-text: {len(found)} functions named {name}', file=sys.stderr)
    sys.exit(2)


def build(wolf, tree, work, source, names, files, calls):
    code = (tree / source).read_text()
    text = '\n'.join(taken(code, name) for name in names)
    for path in files:
        if text.count(f'"{path}"') != 1:
            print(f'sudo-text: {source} no longer names {path} once', file=sys.stderr)
            sys.exit(2)
        text = text.replace(f'"{path}"', '"given"')
    work.mkdir(parents=True, exist_ok=True)
    if (tree / SHARED).exists():
        (work / 'chars.lu').write_text((tree / SHARED).read_text())
    arms = ''.join(f"""    if what == "{name}" {{
        let got = {call}
        print("[{{got}}]")
        return 0
    }}
""" for name, call in calls.items())
    (work / 'sudotext.lu').write_text(('use std.fmt\n\n' if 'fmt.' in text else '') + text + """
fn main() -> int {
    let what = env_args()[0]
    let given = fs_read_text("given") else ""
""" + arms + """    2
}
""")
    built = subprocess.run([wolf, 'build', '--no-cache', 'sudotext.lu', '-o', 'sudotext'], cwd=work)
    if built.returncode != 0:
        print(f'sudo-text: {source}: wolf build exit {built.returncode}', file=sys.stderr)
        sys.exit(2)


def main():
    if len(sys.argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    wolf, tree, top = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]).resolve()
    failed = 0
    for source, names, files, calls, groups in PROGRAMS:
        work = top / Path(source).stem
        build(wolf, tree, work, source, names, files, calls)
        for group, function, row, data, want in ROWS:
            if group not in groups:
                continue
            (work / 'given').write_bytes(data)
            run = subprocess.run([work / 'sudotext', function], cwd=work, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
            good = run.returncode == 0 and run.stdout == b'[' + want + b']\n'
            failed += not good
            said = '' if good else f': exit {run.returncode}, {run.stdout!r}, {run.stderr!r}, wanted {want!r}'
            print(f'{"PASS" if good else "FAIL"} {group} {function} {row}{said}', flush=True)
    print(f'sudo-text: {len(ROWS) - failed} passed, {failed} failed')
    return 1 if failed else 0


sys.exit(main())
