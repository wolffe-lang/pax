"""Read each four-job batch independently. Never infer the kind of a descriptor from the syscall number."""
import pathlib
import re
import sys


def windows(text):
    blocks = {}
    for m in re.finditer(r'^BENCH KLOCK round=(\d+) jobs=4 at=(before|after) begin\n(.*?)^BENCH KLOCK round=\1 jobs=4 at=\2 end$', text, re.M | re.S):
        k = (int(m[1]), m[2])
        if k in blocks:
            raise ValueError('duplicate snapshot ' + str(k))
        blocks[k] = m[3]
    if set(blocks) != {(r, s) for r in range(3) for s in ('before', 'after')}:
        raise ValueError('need three complete four-job windows')
    return [(blocks[r, 'before'], blocks[r, 'after']) for r in range(3)]


def delta(pair, tag, count):
    vals = []
    for body in pair:
        lines = re.findall('^' + re.escape(tag) + r'((?: [0-9]+){' + str(count) + '})$', body, re.M)
        if len(lines) != 1:
            raise ValueError(f'{tag}: {len(lines)} lines')
        vals.append(list(map(int, lines[0].split())))
    ds = [b - a for a, b in zip(*vals)]
    if min(ds) < 0:
        raise ValueError(tag + ': counter reset')
    return ds


def kinds(pair):
    f, d, other = delta(pair, 'fstat-kinds', 3)
    if f + d + other == 0:
        raise ValueError('no fstat')
    return f'regular={f} directory={d} other={other} total={f+d+other}'


def fixture(a, b):
    return ''.join(f'BENCH KLOCK round={r} jobs=4 at={side} begin\n{body}\nBENCH KLOCK round={r} jobs=4 at={side} end\n'
                   for r in range(3) for side, body in [('before', a), ('after', b)])


def selftest():
    a, b = 'fstat-kinds 8 0 3', 'fstat-kinds 9 636 3'
    assert kinds(windows(fixture(a, b))[0]) == 'regular=1 directory=636 other=0 total=637'
    for bad in [fixture(a, a), fixture(b, a), fixture(a, ''), fixture(a, b + '\n' + b), fixture(a,b) * 2, '']:
        try:
            kinds(windows(bad)[0])
        except ValueError:
            continue
        raise AssertionError(bad)
    print('PASS FSTAT-KINDS selftest')


def main(text):
    try:
        for i, pair in enumerate(windows(text)):
            print('PASS FSTAT-KINDS round', i, kinds(pair))
    except ValueError as e:
        print('FAIL FSTAT-KINDS', e)
        return 1
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        selftest()
    else:
        sys.exit(main(pathlib.Path(sys.argv[1]).read_text(errors='replace')))
