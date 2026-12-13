"""File-door guest evidence. Counters are read on the two sides of each scenario, not since boot."""
import re
import sys


def evaluate(text, n, timed, volume=False):
    rows = {}
    for name in ('calls', 'position', 'race', 'claim', 'clear', 'signal', 'trace', 'mm', 'eligible') + (('volume',) if volume else ()):
        lines = re.findall(r'^DOOR ' + name + r' (\d+) (\d+) (\d+)$', text, re.M)
        snaps = [re.findall(r'^D ' + name + f' {side} begin\n(.*?)^D ' + name + f' {side} end$', text, re.S | re.M) for side in (0, 1)]
        why = []
        if len(lines) != 1 or any(len(x) != 1 for x in snaps):
            why.append('missing or repeated probe/snapshots')
        counters = []
        if not why:
            for snap in snaps:
                values = re.findall(r'^door-count((?: [0-9]+){29})$', snap[0], re.M)
                if len(values) != 1:
                    why.append('no unique door ledger')
                    break
                counters.append(list(map(int, values[0].split())))
        d = [0]*29
        if not why:
            d = [b-a for a,b in zip(*counters)]
            if min(d) < 0:
                why.append('counter went backwards')
        # Values on the wire are words 3..31. The first four are attempts,
        # the next four direct completions, in order read, pread, fstat, seek.
        d = [0]*3 + d
        ok, x, y = map(int,lines[0]) if len(lines)==1 else (0,0,0)
        if ok != 1:
            why.append('guest oracle failed')
        def require(row, condition):
            rows[row] = why.copy() + ([] if condition else [f'{name}: x={x} y={y} counters={d[3:]}'])
        if name == 'calls':
            require('DOOR-CALLS', min(d[7:11]) > 0 and d[21] > 0 and d[22] > 0 and x >= 1 and y >= 1)
        elif name == 'position':
            require('FS-POSITION', x > 0 and y > 0 and x+y == 4096 and d[7] > 0 and d[13] > 0)
        elif name == 'race':
            require('FS-READ-RACE', x >= 64 and y == 0 and d[8] > 0 and d[9] > 0)
        elif name == 'claim':
            require('FS-CLAIM', d[12] > 0 and d[17] == d[12] and d[27] == 0 and d[13] > 0 and d[13] == d[14])
            require('FS-MIXED', x > 0 and y > 0 and d[20] > 0)
        elif name == 'clear':
            require('FS-CLEAR', d[13] == d[14] and d[13] >= 4 and d[15] >= 2 and d[16] == 0 and x >= 2 and y >= 2)
        elif name == 'signal':
            require('DOOR-SIGNAL', x == 10000 and (not timed or y <= 10000) and d[8] > 0 and d[18] > 0)
        elif name == 'trace':
            require('DOOR-TRACE', x == 1 and y == 17 and d[8] > 0 and d[30] == 0)
        elif name == 'volume':
            require('FS-VOLUME', x != 1 and y == 8192 and d[13] >= 2 and d[13] == d[14] and d[9] == 0 and d[8] == 1)
        elif name == 'mm':
            require('DOOR-MM', x >= 32 and y < 1000000 and d[8] > 0 and d[11] > 0 and d[28] == 0)
        else:
            require('DOOR-ELIGIBLE', d[19] > 0 and d[8] == 0 and d[29] == 0)
    rows['LEDGER-SNAPSHOT'] = [] if re.findall(r'^DOOR snapshot (.*)$', text, re.M)==['ok'] else ['unstable, missing or leaked snapshot']
    return rows


def selftest():
    samples = {'calls':(1,1), 'position':(2048,2048), 'race':(64,0), 'claim':(2,3), 'clear':(2,2),
               'signal':(10000,1), 'trace':(1,17), 'mm':(32,512), 'eligible':(1,0)}
    def transcript(bad=''):
        log = ''
        for name, (x,y) in samples.items():
            for side in (0,1):
                v = [0]*32
                if side:
                    for i in (7,8,9,10,11,12,13,14,15,17,18,19,20,21,22):v[i]=5
                    if name=='eligible':v[8]=0
                    if bad=='unlocked' and name=='claim':v[17]=0
                    if bad=='ignore' and name=='claim':v[12]=0;v[27]=1
                    if bad=='leak' and name=='clear':v[14]-=1
                tag = f'D {name} {side}'
                log += tag+' begin\ndoor-count '+ ' '.join(map(str,v[3:]))+'\n'+tag+' end\n'
            log += f'DOOR {name} {int(name!=bad)} {x} {y}\n'
        return log+'DOOR snapshot ok\n'
    def reds(log):return {k for k,v in evaluate(log,4,True).items() if v}
    assert not reds(transcript())
    assert reds(transcript('unlocked'))=={'FS-CLAIM'}
    assert reds(transcript('ignore'))=={'FS-CLAIM'}
    assert reds(transcript('leak'))=={'FS-CLEAR'}
    assert len(reds(''))==len(reds(transcript()*2))==11
    for name in samples:assert reds(transcript(name))
    assert reds(transcript().replace('10000 1\n','10000 10001\n'))=={'DOOR-SIGNAL'}
    print('PASS DOOR-ROWS: missing, duplicate, bad oracle, long stop, ignored claim and leaked claim')


if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:selftest()
    else:
        with open(sys.argv[1],errors='replace') as f:rows=evaluate(f.read(),int(sys.argv[2]),'--kvm' in sys.argv)
        for row,why in rows.items():print('FAIL' if why else 'PASS',row,*why)
        sys.exit(int(any(rows.values())))
