#!/usr/bin/env python3
"""tests/mpx6-smp's text kind: /proc/pax-cpus's text across its frames (tests/mpx6-smp.d/textprobe.c's lines).

The test build pads the file's text (`pax.textpad=N`: a last line of N bytes, byte i `a` + i % 26, then a newline), so
that at 16 processors it takes more than one frame. The rows:

  PAXCPUS-READS   (text-reads: `pax.textpad=9000`) one open's text read whole crosses two frame edges, holds every
                  processor's line, no `more` line and the pad intact as its last line; read from 0 a byte at a time
                  and 4,097 bytes at a time it is the same bytes (FNV-1a); 2 bytes across each edge, a frame from its
                  first byte and the last 3 bytes are the text's at those offsets; a read whose destination's last page
                  is unmapped is refused whole (EFAULT) and the next read starts at the same offset; a read at the end
                  and one past it return 0.
  PAXIO-GIVEN     (text-reads, `pax.givenfake=20`: 20 fake devices, device k with (7k mod 5) + 1 blocks given up)
                  /proc/pax-io lists 16 `io-given-up` lines, the devices with the most blocks, most first, ties by
                  device order; `io-given-up-more D B` the devices and blocks not listed; `io-given-up-total D B`
                  every device's, listed or not: listed + more = total, and each the fakes' own figures.
  TEXT-CLOSE      (text-reads) 100 opens of the padded file, each read whole and closed: none refused or short, and
                  MemFree after them is MemFree before (every frame given back).
  TEXT-FRAMES-FAIL (text-fail: `pax.textpad=9000 pax.textfail=1`) the test build refuses frame K past a generation's first
                  (1 the index), then K + 1 of the next, ...: each such open answers ENOMEM with MemFree the same
                  around it, the refusals the test build logs are those frames in order, and the first open past them
                  reads a whole text (as PAXCPUS-READS's form) of as many frames as were refused.
  TEXT-FRAMES-CAP (text-cap: a pad past the file's frames) both opens answer ENOMEM, MemFree the same around each, and
                  /proc/pax-io's `text-refused` count up by one at each; /proc/pax-held still opens.

  text-rows.py SERIAL --kind text-reads|text-fail|text-cap --smp N   the rows on a boot's transcript; exit 0 or 1
  text-rows.py --selftest                                           the rows on canned transcripts, green and red
"""
import argparse
import math
import re
import sys
from pathlib import Path

ENOMEM, EFAULT, PAGE = -12, -14, 4096


def fnv(b):
    h = 0xcbf29ce484222325
    for x in b:
        h = ((h ^ x) * 0x100000001b3) & 0xffffffffffffffff
    return f'{h:016x}'


def pattern(n):
    return bytes(97 + i % 26 for i in range(n)) + b'\n'


def word(text, w):
    m = re.search(rf'testwords: {re.escape(w)}=(\d+)', text)
    return int(m[1]) if m else None


def bodies(text):
    return [m[1].encode('latin-1') for m in re.finditer(r'(?:^|\n)TEXT-BODY begin\n(.*?)TEXT-BODY end\n', text, re.S)]


def form(text, tag, n, pad):
    """(the guest's TEXT-FORM figures for `tag`, what is wrong with them): every processor's line there, no `more` line,
    a newline at the end, and the pad (when asked) its last line, whole. The probe computes them on the text it read; the
    TEXT-BODY dump beside them is the record, never judged (a kernel line may land inside it)."""
    m = re.search(rf'^TEXT-FORM {tag} len (\d+) cpus (\d+) more (\d+) last (\d+) pattern ([01]) newline ([01])$', text, re.M)
    if not m:
        return None, [f'no `TEXT-FORM {tag}` line']
    f = dict(zip(('len', 'cpus', 'more', 'last', 'pattern', 'newline'), map(int, m.groups())))
    why = []
    if f['cpus'] != n:
        why.append(f'{f["cpus"]} processor lines, want {n}')
    if f['more']:
        why.append(f'{f["more"]} `more` lines')
    if not f['newline']:
        why.append('no newline at its end')
    if pad is not None and (f['last'] != pad or not f['pattern']):
        why.append(f'its last line is not the pad of {pad} pattern bytes ({f["last"]} bytes, pattern {f["pattern"]})')
    return f, why


def fields(line):
    out = {}
    for k, v in re.findall(r'\b(len|reads|first|last|fnv|off|want|got|next|bytes|refused|short|memfree|then|exp|efnv|ebytes|expbytes) (-?[0-9a-f]+(?: -?\d+)?)\b',
                           line):
        out.setdefault(k, v)
    return out


GIVEN_LINES = 16


def given_fake(k):
    return (7 * k) % 5 + 1


def given_row(text):
    """PAXIO-GIVEN's (ok, what) from the probe's TEXT-IO read of /proc/pax-io."""
    fakes = word(text, 'pax.givenfake')
    m = re.search(r'(?:^|\n)TEXT-IO begin\n(.*?)TEXT-IO end len (-?\d+)\n', text, re.S)
    io = '\n'.join(x[len('TEXT-IO '):] for x in (m[1].splitlines() if m else []) if x.startswith('TEXT-IO '))
    if fakes is None:
        return False, 'the test build\'s fake devices were not seen (`testwords: pax.givenfake=`)'
    if not m:
        return False, 'no read of /proc/pax-io (TEXT-IO)'
    listed = [(d, int(b)) for d, b in re.findall(r'^io-given-up (\S+) (\d+)$', io, re.M)]
    more = re.search(r'^io-given-up-more (\d+) (\d+)$', io, re.M)
    total = re.search(r'^io-given-up-total (\d+) (\d+)$', io, re.M)
    want = sorted(((given_fake(k), k) for k in range(fakes)), key=lambda x: (-x[0], x[1]))
    top = [(f'fake{k}', b) for b, k in want[:GIVEN_LINES]]
    rest = want[GIVEN_LINES:]
    why = []
    if listed != top:
        why.append(f'listed {listed[:4]}... ({len(listed)}), want the {len(top)} with the most, most first, ties by '
                   f'device order: {top[:4]}...')
    want_more = (len(rest), sum(b for b, _ in rest))
    got_more = (int(more[1]), int(more[2])) if more else None
    if (got_more if rest else got_more is not None) != (want_more if rest else False):
        why.append(f'io-given-up-more {got_more}, want {want_more if rest else "none"}')
    got_total = (int(total[1]), int(total[2])) if total else None
    want_total = (fakes, sum(b for b, _ in want))
    if got_total != want_total:
        why.append(f'io-given-up-total {got_total}, want {want_total} (every device, listed or not)')
    elif got_more and (len(listed) + got_more[0], sum(b for _, b in listed) + got_more[1]) != got_total:
        why.append(f'listed {len(listed)} devices {sum(b for _, b in listed)} blocks + more {got_more} is not the total '
                   f'{got_total}')
    if why:
        return False, '; '.join(why)
    return True, (f'{fakes} devices giving blocks up: the {len(listed)} with the most listed, most first, ties by '
                  f'device order; more {got_more} and listed sum to the total {got_total}')


def judge(text, kind, n):
    text = text.replace('\r', '')
    lines = []

    def ok(row, what):
        lines.append(f'PASS {row} smp={n} {kind}: {what}')

    def bad(row, why):
        lines.append(f'FAIL {row} smp={n} {kind}: ' + '; '.join(why))

    done = 'TEXT-PROBE done' in text
    pad = word(text, 'pax.textpad')
    if kind == 'text-reads':
        why = []
        if pad is None:
            why.append('the test build\'s pad word was not seen (`testwords: pax.textpad=`)')
        whole = re.search(r'^TEXT-READ whole (.*)$', text, re.M)
        fm, fwhy = form(text, 'whole', n, pad)
        if not whole or fm is None:
            bad('PAXCPUS-READS', why + fwhy + [f'no whole read{"" if done else " (the probe did not finish)"}'])
        else:
            w = fields(whole[1])
            L, H = int(w.get('len', -1)), w.get('fnv')
            if fm['len'] != L:
                why.append(f'the whole read says len {L}, its form line {fm["len"]}')
            if w.get('next') != '0':
                why.append(f'the read after the whole text returned {w.get("next")}, want 0')
            if L <= 2 * PAGE:
                why.append(f'its {L} bytes do not cross two frame edges (want more than {2 * PAGE})')
            why += fwhy
            for way, piece in (('one', 1), ('k4097', 4097)):
                m = re.search(rf'^TEXT-READ {way} (.*)$', text, re.M)
                f = fields(m[1]) if m else {}
                want = dict(len=str(L), reads=str(math.ceil(L / piece)), first=str(min(piece, L)), last='0', fnv=H)
                if any(f.get(x) != want[x] for x in want):
                    why.append(f'read {piece} bytes at a time: {m[1] if m else "no line"}; want len {L} reads '
                               f'{want["reads"]} first {want["first"]} last 0 fnv {H}')
            for what, off, cnt in (('edge', 4095, 2), ('edge', 8191, 2), ('frame', 4096, 4096), ('tail', L - 3, 8),
                                   ('end', L, 16), ('past', L + 5000, 16)):
                m = re.search(rf'^TEXT-READ {what} off {off} (.*)$', text, re.M)
                f = fields(m[1]) if m else {}
                e = min(cnt, max(L - off, 0))
                if int(f.get('exp', -1)) != e or int(f.get('got', -99)) != e or (e and f.get('fnv') != f.get('efnv')) or \
                        (e and e <= 8 and f.get('bytes') != f.get('ebytes')):
                    why.append(f'{cnt} bytes at {off}: {m[1] if m else "no line"}; want got {e}, the whole read\'s bytes there')
            m = re.search(r'^TEXT-READ fault off 100 want 200 got (-?\d+) then got (-?\d+)(?: bytes ([0-9a-f]+))? expbytes ([0-9a-f]+)$',
                          text, re.M)
            if not m or int(m[1]) != EFAULT or int(m[2]) != 10 or m[3] != m[4]:
                why.append(f'a read into a half-mapped destination: {m[0] if m else "no line"}; want got {EFAULT} then got '
                           f'10 bytes, the whole read\'s at 100 (refused whole, the offset kept)')
            if why:
                bad('PAXCPUS-READS', why)
            else:
                ok('PAXCPUS-READS', f'{L} bytes over {math.ceil(L / PAGE)} frames, the pad of {pad} last; whole, 1-byte '
                                    f'and 4,097-byte reads the same bytes ({H}); both edges, a frame, the tail, '
                                    'EFAULT whole with the offset kept, 0 at and past the end (the guest\'s figures)')
        g_ok, g_what = given_row(text)
        (ok if g_ok else lambda r, w: bad(r, [w]))('PAXIO-GIVEN', g_what)
        m = re.search(r'^TEXT-CLOSE opens 100 refused (-?\d+) short (-?\d+) memfree (-?\d+) (-?\d+)$', text, re.M)
        if not m:
            bad('TEXT-CLOSE', [f'no TEXT-CLOSE line{"" if done else " (the probe did not finish)"}'])
        elif m[1] != '0' or m[2] != '0' or m[3] != m[4] or int(m[3]) <= 0:
            bad('TEXT-CLOSE', [f'100 opens: {int(m[1])} refused, {int(m[2])} short, MemFree {m[3]} kB before and {m[4]} after '
                               f'({int(m[4]) - int(m[3]):+d} kB); want none, none and the same'])
        else:
            ok('TEXT-CLOSE', f'100 opens, reads and closes of the padded file: none refused or short, MemFree {m[3]} kB '
                             'before and after')
    elif kind == 'text-fail':
        why = []
        k = word(text, 'pax.textfail')
        if k is None or pad is None:
            why.append('the test build\'s words were not seen (`testwords: pax.textpad=`, `testwords: pax.textfail=`)')
        opens = [(int(i), int(g), m) for i, g, m in
                 re.findall(r'^TEXT-FAIL open (\d+) got (-?\d+)(.*)$', text, re.M)]
        good = [o for o in opens if o[1] >= 0]
        begin = text.find('\nTEXT-FAIL begin\n')
        early = [int(x) for x in re.findall(r'testwords: pax\.textfail refused frame (\d+)', text[:max(begin, 0)])]
        refusals = [int(x) for x in re.findall(r'testwords: pax\.textfail refused frame (\d+)', text[max(begin, 0):])]
        if begin < 0:
            why.append('no `TEXT-FAIL begin` line: the probe\'s opens cannot be told from any before them')
        if early:
            why.append(f'frames {early} refused before the probe\'s opens (`TEXT-FAIL begin`): the knob was spent by '
                       'another open, so these opens do not test it')
        fm, fwhy = form(text, 'open', n, pad)
        if not good or fm is None or k is None:
            bad('TEXT-FRAMES-FAIL', why + [f'no open read a text: {[(i, g) for i, g, _ in opens]}' +
                                          ('' if done else ' (the probe did not finish)')])
        else:
            first = good[0]
            f = fields(first[2])
            L = int(f.get('len', -1))
            frames = math.ceil(L / PAGE)            # the text's; past its first: the index and frames - 1 more
            want_refused = list(range(k, frames + 1))
            if fm['len'] != L:
                why.append(f'open {first[0]} says len {L}, its form line {fm["len"]}')
            if frames < 2:
                why.append(f'its {L} bytes take one frame: nothing past the first to refuse')
            why += fwhy
            before = [o for o in opens if o[0] < first[0]]
            if [o[0] for o in before] != list(range(1, len(want_refused) + 1)) or any(o[1] != ENOMEM for o in before):
                why.append(f'opens before the first that read: {[(i, g) for i, g, _ in before]}; want '
                           f'{len(want_refused)} each ENOMEM ({ENOMEM}), the frames past the first {want_refused}')
            if refusals != want_refused:
                why.append(f'the test build refused frames {refusals}, want {want_refused}')
            nomem = sum(1 for o in opens if o[1] == ENOMEM)
            if len(refusals) != nomem:
                why.append(f'the test build refused {len(refusals)} frames, yet {nomem} opens answered ENOMEM (open '
                           f'{first[0]} read {L} bytes): an open must fail whole when any frame of its text does')
            for i, g, rest in opens:
                mf = re.search(r'memfree (-?\d+) (-?\d+)', rest)
                if not mf or mf[1] != mf[2] or int(mf[1]) <= 0:
                    why.append(f'open {i}: MemFree {mf[1] + " then " + mf[2] if mf else "not read"} (kB): want the same '
                               'before and after')
            if why:
                bad('TEXT-FRAMES-FAIL', why)
            else:
                ok('TEXT-FRAMES-FAIL', f'frames {want_refused} past the first refused in turn: each open ENOMEM with '
                                       f'MemFree the same around it; open {first[0]} read the whole text, {L} bytes over '
                                       f'{frames} frames, the pad of {pad} last')
    elif kind == 'text-cap':
        why = []
        opens = re.findall(r'^TEXT-CAP open (\d+) got (-?\d+).* memfree (-?\d+) (-?\d+) refused (-?\d+) (-?\d+)$', text, re.M)
        if pad is None:
            why.append('the test build\'s pad word was not seen (`testwords: pax.textpad=`)')
        if len(opens) != 2:
            why.append(f'{len(opens)} TEXT-CAP opens, want 2{"" if done else " (the probe did not finish)"}')
        for i, g, m0, m1, r0, r1 in opens:
            if int(g) != ENOMEM:
                why.append(f'open {i} got {g}, want ENOMEM ({ENOMEM}): a text past the file\'s frames')
            if m0 != m1 or int(m0) <= 0:
                why.append(f'open {i}: MemFree {m0} then {m1} kB, want the same')
            if int(r0) < 0 or int(r1) != int(r0) + 1:
                why.append(f'open {i}: /proc/pax-io\'s text-refused {r0} then {r1}, want one more')
        h = re.search(r'^TEXT-CAP pax-held len (-?\d+)$', text, re.M)
        if not h or int(h[1]) <= 0:
            why.append(f'/proc/pax-held read {h[1] if h else "nothing"}: want its text')
        if why:
            bad('TEXT-FRAMES-CAP', why)
        else:
            ok('TEXT-FRAMES-CAP', f'a pad of {pad} past the file\'s frames: both opens ENOMEM, MemFree the same around '
                                  f'each, text-refused {opens[0][4]} to {opens[1][5]}; /proc/pax-held reads')
    return lines


def canned(kind, n=16, pad=9000, plant=None):
    """A transcript as the probe and the test build would print it, with `plant` the kernel's fault."""
    head = ''.join(f'cpu {i} apic {i} runs current idle ticks 5\n' for i in range(n))
    body = b'available 16\n' + head.encode() + (pattern(pad) if plant != 'nopad' else b'')
    L = len(body)
    t = [f'testwords: pax.textpad={pad} (a test kernel)'] if plant != 'nopad' else []

    def tform(tag, b):
        nl = b'\n'
        lines = b.split(nl)
        last = b[:-1].rsplit(nl, 1)[-1] if b.endswith(nl) else lines[-1]
        cpus = sum(1 for x in lines if x.startswith(b'cpu '))
        more = sum(1 for x in lines if x.startswith(b'more '))
        pat = int(bool(last) and last == pattern(len(last))[:-1])
        return f'TEXT-FORM {tag} len {len(b)} cpus {cpus} more {more} last {len(last)} pattern {pat} newline {int(b.endswith(nl))}'

    def dump(b):                                 # the record: a kernel line may land inside it, never judged
        d = b.decode()
        if plant == 'interleave':
            d = d[:len(d) // 2] + '\ntestwords: the TSC runs at 2693574029 Hz (a test kernel)\n' + d[len(d) // 2:]
        return ['TEXT-BODY begin', d + 'TEXT-BODY end']

    def at(off, cnt, what):
        got = body[off:off + cnt] if off < L else b''
        if plant == 'straddle' and off < L:     # P2: the copy stops at its frame's end
            got = body[off:min(off + cnt, (off // PAGE + 1) * PAGE)]
        e = body[off:off + cnt] if off < L else b''
        s = f'TEXT-READ {what} off {off} want {cnt} got {len(got)}'
        if got:
            s += f' fnv {fnv(got)}' + (f' bytes {got.hex()}' if len(got) <= 8 else '')
        s += f' exp {len(e)}'
        if e:
            s += f' efnv {fnv(e)}' + (f' ebytes {e.hex()}' if len(e) <= 8 else '')
        return s
    if kind == 'text-reads':
        t.append('testwords: pax.givenfake=20 (a test kernel)')
        fk = sorted(((given_fake(k), k) for k in range(20)), key=lambda x: (-x[0], x[1]))
        if plant == 'firstgiven':                # the first 16 devices, not the 16 with the most
            fk = [(given_fake(k), k) for k in range(20)]
        shown, rest = fk[:GIVEN_LINES], fk[GIVEN_LINES:]
        io = ''.join(f'io-given-up fake{k} {b}\n' for b, k in shown)
        io += f'io-given-up-more {len(rest)} {sum(b for b, _ in rest)}\n'
        tot = sum(given_fake(k) for k in range(20)) - (sum(b for b, _ in rest) if plant == 'listedtotal' else 0)
        io += f'io-given-up-total 20 {tot}\ntext-refused 0\n'
        t += ['TEXT-IO begin'] + [f'TEXT-IO {x}' for x in io.splitlines()] + [f'TEXT-IO end len {len(io)}']

        def by(way, piece):
            reads, out, off, first = 0, b'', 0, None
            while off < L:
                end = min(off + piece, L)
                if plant == 'straddle':
                    end = min(end, (off // PAGE + 1) * PAGE)
                out += body[off:end]
                first = end - off if first is None else first
                off = end
                reads += 1
            return f'TEXT-READ {way} len {len(out)} reads {reads} first {first} last 0 fnv {fnv(out)}'
        t += [f'TEXT-READ whole len {L} next 0 fnv {fnv(body)}', tform('whole', body)] + dump(body) + [
              by('one', 1), by('k4097', 4097), at(4095, 2, 'edge'), at(8191, 2, 'edge'), at(4096, 4096, 'frame'),
              at(L - 3, 8, 'tail'),
              f'TEXT-READ fault off 100 want 200 got {EFAULT if plant != "partial" else 50} then got 10 bytes '
              f'{body[100 + (50 if plant == "partial" else 0):110 + (50 if plant == "partial" else 0)].hex()} '
              f'expbytes {body[100:110].hex()}',
              at(L, 16, 'end'), at(L + 5000, 16, 'past'),
              f'TEXT-CLOSE opens 100 refused 0 short 0 memfree 400000 {400000 - (800 if plant == "leak" else 0)}',
              'TEXT-PROBE done']
    elif kind == 'text-fail':
        frames = math.ceil(L / PAGE)
        t.append('testwords: pax.textfail=1 (a test kernel)')
        if plant == 'early':                     # the probe's own warm-up spends refusal 1 (v2's transcript)
            t.append('testwords: pax.textfail refused frame 1')
        t.append('TEXT-FAIL begin')
        i = 0
        for k in range(2 if plant == 'early' else 1, frames + 1):
            i += 1
            t.append(f'testwords: pax.textfail refused frame {k}')
            if plant == 'short':                 # P3: the open reads the text written so far
                part = body[:k * PAGE] if k > 1 else body[:PAGE]
                t += [f'TEXT-FAIL open {i} got 0 len {len(part)} fnv {fnv(part)} memfree 400000 400000',
                      tform('open', part)] + dump(part)
                break
            t.append(f'TEXT-FAIL open {i} got {ENOMEM} memfree 400000 {400000 - (4 * (k - 1) if plant == "leak" else 0)}')
        else:
            t += [f'TEXT-FAIL open {i + 1} got 0 len {L} fnv {fnv(body)} memfree 400000 400000',
                  tform('open', body)] + dump(body)
        t.append('TEXT-PROBE done')
    elif kind == 'text-cap':
        t = [f'testwords: pax.textpad=40000 (a test kernel)']
        for i in (1, 2):
            if plant == 'opened':
                t.append(f'TEXT-CAP open {i} got 0 len 4096 memfree 400000 400000 refused 0 0')
            else:
                r = i - 1 if plant != 'uncounted' else 0
                t.append(f'TEXT-CAP open {i} got {ENOMEM} memfree 400000 400000 refused {r} {r + (plant != "uncounted")}')
        t += ['TEXT-CAP pax-held len 2100', 'TEXT-PROBE done']
    return '\n'.join(t) + '\n'


def selftest():
    cases = [  # (kind, plant, {row: '' green or a word of its failure})
        ('text-reads', None, {'PAXCPUS-READS': '', 'TEXT-CLOSE': ''}),
        ('text-reads', 'straddle', {'PAXCPUS-READS': 'read 4097 bytes at a time', 'TEXT-CLOSE': ''}),
        ('text-reads', 'nopad', {'PAXCPUS-READS': 'pad word was not seen'}),
        ('text-reads', 'partial', {'PAXCPUS-READS': 'half-mapped destination'}),
        ('text-reads', 'leak', {'TEXT-CLOSE': '-800 kB', 'PAXCPUS-READS': ''}),
        ('text-reads', None, {'PAXIO-GIVEN': ''}),
        ('text-reads', 'firstgiven', {'PAXIO-GIVEN': 'want the 16 with the most', 'PAXCPUS-READS': ''}),
        ('text-reads', 'listedtotal', {'PAXIO-GIVEN': 'io-given-up-total (20, 56), want (20, 60)'}),
        ('text-fail', None, {'TEXT-FRAMES-FAIL': ''}),
        ('text-fail', 'short', {'TEXT-FRAMES-FAIL': 'yet 0 opens answered ENOMEM (open 1 read'}),
        ('text-fail', 'leak', {'TEXT-FRAMES-FAIL': 'MemFree 400000 then 399996'}),
        ('text-fail', 'early', {'TEXT-FRAMES-FAIL': 'frames [1] refused before the probe\'s opens'}),
        ('text-reads', 'interleave', {'PAXCPUS-READS': '', 'PAXIO-GIVEN': '', 'TEXT-CLOSE': ''}),
        ('text-fail', 'interleave', {'TEXT-FRAMES-FAIL': ''}),
        ('text-cap', None, {'TEXT-FRAMES-CAP': ''}),
        ('text-cap', 'opened', {'TEXT-FRAMES-CAP': 'want ENOMEM'}),
        ('text-cap', 'uncounted', {'TEXT-FRAMES-CAP': 'want one more'}),
    ]
    bad = []
    for kind, plant, want in cases:
        got = {re.match(r'(PASS|FAIL) (\S+)', x)[2]: x for x in judge(canned(kind, plant=plant), kind, 16)}
        for row, w in want.items():
            g = got.get(row, '')
            if not (g.startswith('PASS ') if w == '' else (g.startswith('FAIL ') and w in g)):
                bad.append(f'{kind} {plant}: {row}: {g or "no line"}')
    # the pad sits where the reads must cross both edges: the canned text is 3 frames
    if math.ceil(len(b'available 16\n') / PAGE) != 1:
        bad.append('canned header')
    if bad:
        print('FAIL TEXT-ROWS-SELFTEST ' + ' | '.join(bad))
        return 1
    print(f'PASS TEXT-ROWS-SELFTEST {len(cases)} cases, each row red or green as it should be')
    return 0


def main(argv):
    if argv == ['--selftest']:
        return selftest()
    ap = argparse.ArgumentParser()
    ap.add_argument('serial')
    ap.add_argument('--kind', required=True, choices=('text-reads', 'text-fail', 'text-cap'))
    ap.add_argument('--smp', required=True, type=int)
    a = ap.parse_args(argv)
    lines = judge(Path(a.serial).read_text(errors='replace'), a.kind, a.smp)
    print('\n'.join(lines))
    return 0 if lines and all(x.startswith('PASS ') for x in lines) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
