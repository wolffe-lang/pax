"""Build windows, including failed, oversized and ineligible file calls."""
from pathlib import Path
import re
import runpy
import sys

lib = runpy.run_path(str(Path(__file__).with_name('door-build.py')))
delta = lib['delta']


def rates(pair):
    counts = [0]*3 + delta(pair, 'door-count', 29)
    report = []
    for k, nr in enumerate((0, 17, 5)):
        attempts, direct = counts[3+k], counts[7+k]
        holds = []
        for snap in pair:
            hits = re.findall(rf'^key sys:{nr} hold [0-9]+ ([0-9]+) ', snap, re.M)
            if len(hits) > 1 or ('more ' in snap and not hits):
                raise ValueError('unreadable locked count for sys:'+str(nr))
            holds.append(int(hits[0]) if hits else 0)
        locked = holds[1] - holds[0]
        report.append(f'{nr}: {direct}/{attempts} direct, {locked} holds')
        if not (0 < attempts and 0 <= locked and direct <= attempts and locked*50 <= attempts and direct*50 >= attempts*49):
            raise ValueError(report[-1])
    if sum(delta(pair, 'fstat-kinds', 3)) != counts[5]:
        raise ValueError('fstat split does not sum to all attempts')
    return '; '.join(report)


def complete(body):
    active = re.findall(r'^active-keys (\d+)$',body,re.M)
    keys = re.findall(r'^key (\S+) hold ',body,re.M)
    if 'more ' in body or len(active)!=1 or not keys or len(keys)!=len(set(keys)) or int(active[0])!=len(keys):
        raise ValueError('missing or duplicate ledger keys')
    return len(keys)


def selftest():
    def snap(n,d):
        vals = [n]*4+[d]*4+[0]*21
        return f'fstat-kinds 0 {n} 0\nactive-keys 1\nkey sys:0 hold 2 {n-d} spin 0 0\ndoor-count '+' '.join(map(str,vals))
    complete(snap(100,98))
    assert rates((snap(0,0),snap(100,98)))
    for fn,x in [(rates,(snap(0,0),snap(100,97))), (complete,snap(100,98)+'\nmore 1'),(complete,'')]:
        try:fn(x)
        except ValueError:continue
        raise AssertionError(x)
    print('PASS LEDGER-COMPLETE and FS-OFF-KLOCK controls')


def main(text):
    bad = False
    for row, fn in [('LEDGER-COMPLETE',lambda p: [complete(x) for x in p]), ('FS-OFF-KLOCK',rates)]:
        try:
            pairs=lib['windows'](text)
        except ValueError as e:
            print('FAIL',row,e)
            bad=True
            continue
        for i,pair in enumerate(pairs):
            try:
                print('PASS',row,'round',i,fn(pair))
            except ValueError as e:
                print('FAIL',row,'round',i,e)
                bad=True
    return int(bad)


if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest()
    elif sys.argv[1]=='--complete':
        text=Path(sys.argv[2]).read_text(errors='replace')
        wanted=int(sys.argv[3])
        blocks=re.findall(r'^BENCH KLOCK round=(\d+) jobs='+str(wanted)+r' at=(before|after) begin\n(.*?)^BENCH KLOCK round=\1 jobs='+str(wanted)+r' at=\2 end$',text,re.M|re.S)
        try:
            if not blocks or len(blocks)%2:raise ValueError('missing snapshot pair')
            for i,(r,side,body) in enumerate(blocks):
                if side!=('before','after')[i%2] or blocks[i-i%2][0]!=r:raise ValueError('out-of-order snapshots')
                complete(body)
        except ValueError as e:
            print('FAIL LEDGER-COMPLETE',e)
            sys.exit(1)
        print('PASS LEDGER-COMPLETE',len(blocks),'snapshots at',wanted,'jobs')
    else:sys.exit(main(Path(sys.argv[1]).read_text(errors='replace')))
