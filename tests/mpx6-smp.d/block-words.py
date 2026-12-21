#!/usr/bin/env python3
# tests/mpx6-smp.d/block-words.py — kernel/block keeps a buffer's state in one 64-bit flags word and the cache's
# books in one 512-word state frame, every bit and word named by a constant. Two changes that each take "the next free"
# bit or word compile together and merge with no textual conflict when their constants are far apart in the file:
# then two flags share a bit, or two counters a word, and each change's rows still pass alone (pax#913 against
# pax#923: the lend's B_LENT, K_LENT and S_LENTWAIT were bit 25, counter 11 and word 111, as B_FAILED, K_GIVEN and
# S_GIVES were). One row:
#   BLOCK-WORDS  in kernel/block/block.lu, each named part of a word holds its own bits or words:
#                - the buffer flags (B_*, not the *_SHIFT counts): every mask apart from every other; a mask of more
#                  than one bit (a field: B_CLASS, B_SN, B_FT) one run of bits, its B_*_SHIFT its lowest;
#                - the cache's counters (K_*), each its own index; the request origins (O_*) too;
#                - the state frame's words (S_*): every word, and every range (S_COUNT's counters, S_UNDER's origins,
#                  S_HDRS's header frames, S_SCRS's and S_DEVF's disks, S_LAT's request latencies), apart from every
#                  other and inside the frame's
#                  512 words; a word used as a range's base (`S_X + ...`) has its span here, or the row is red;
#                - the partition table words (S_PT_*, the S_PTF frame's): each its own index below PTW;
#                - a chain entry's tag bits (EF_*): apart from each other and below the origin's byte (bit 8).
#                Each of those constants is a literal.
#   block-words.py ROOT        the row for a checkout (exit 1 when red)
#   block-words.py --selftest  the row red and green on synthetic constant tables
import pathlib, re, sys

FILE = 'kernel/block/block.lu'
CONST = re.compile(r'^(?:pub )?const ([A-Z][A-Z0-9_]*): u64 = ([^/\n]*?)\s*(?://.*)?$', re.M)
FRAME = 512  # the state frame's words (`st`, `put_st`: i < 512)
# A range's span, from other constants of the file: (base, how its span is found, what it holds).
SPANS = {
    'S_HDRS': (lambda c: c['NB'] // c['HPF'], 'NB / HPF header frames'),
    'S_COUNT': (lambda c: 1 + max(v for k, v in c.items() if k.startswith('K_')), "the K_* counters"),
    'S_UNDER': (lambda c: 1 + max(v for k, v in c.items() if k.startswith('O_')), "the O_* origins"),
    'S_SCRS': (lambda c: c['DISKS'], 'DISKS sector frames'),
    'S_DEVF': (lambda c: c['DISKS'] * c['DEVF'], 'DISKS x DEVF device-table frames'),
    'S_LAT': (lambda c: c['LAT_WORDS'], 'LAT_WORDS request-latency words (pax#957)'),
    'S_IO': (lambda c: c['IO_WORDS'], 'IO_WORDS block-layer counters and the map\'s top frames (px261)'),
}


def code(text):
    """The text without its comments (`//` to the line's end; no string here holds `//`)."""
    return '\n'.join(line.split('//')[0] for line in text.splitlines())


def constants(text, why):
    out = {}
    for m in CONST.finditer(text):
        name, value = m[1], m[2].strip()
        if re.fullmatch(r'0x[0-9a-fA-F_]+|[0-9_]+', value):
            out[name] = int(value.replace('_', ''), 0)
        elif re.match(r'(?:B|K|S|O|EF)_', name):
            why.append(f'{name} is not a literal ({value})')
    return out


def check_text(text):
    why = []
    c = constants(text, why)
    flags = {k: v for k, v in c.items() if k.startswith('B_') and not k.endswith('_SHIFT')}
    names = sorted(flags, key=lambda k: flags[k])
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = flags[a] & flags[b]
            if both:
                bits = [n for n in range(64) if both >> n & 1]
                why.append(f'{a} and {b} share bit{"s" if len(bits) > 1 else ""} {",".join(map(str, bits))}')
    for k, v in flags.items():
        if v == 0 or v >> 64:
            why.append(f'{k} is {v}: not a mask of the 64-bit flags word')
            continue
        low = (v & -v).bit_length() - 1
        if (v >> low) & ((v >> low) + 1):
            why.append(f'{k} ({v:#x}) is not one run of bits')
        if k + '_SHIFT' in c and c[k + '_SHIFT'] != low:
            why.append(f'{k}_SHIFT is {c[k + "_SHIFT"]}, {k}\'s lowest bit is {low}')
    for prefix, what in (('K_', 'counter'), ('O_', 'origin'), ('EF_', 'entry tag')):
        seen = {}
        for k, v in sorted(c.items()):
            if k.startswith(prefix):
                if prefix == 'EF_':
                    continue
                if v in seen:
                    why.append(f'{k} and {seen[v]} are the same {what}, {v}')
                seen.setdefault(v, k)
    tags = {k: v for k, v in c.items() if k.startswith('EF_')}
    tnames = sorted(tags)
    for i, a in enumerate(tnames):
        if tags[a] == 0 or tags[a] >> 8:
            why.append(f'{a} ({tags[a]:#x}) is not a tag bit below the origin\'s byte')
        for b in tnames[i + 1:]:
            if tags[a] & tags[b]:
                why.append(f'{a} and {b} share a tag bit')
    pt = {k: v for k, v in c.items() if k.startswith('S_PT_')}
    seen = {}
    for k, v in sorted(pt.items()):
        if v in seen:
            why.append(f'{k} and {seen[v]} are the same partition-table word, {v}')
        seen.setdefault(v, k)
        if 'PTW' in c and v >= c['PTW']:
            why.append(f'{k} is word {v}, past PTW ({c["PTW"]})')
    words = {k: v for k, v in c.items() if k.startswith('S_') and not k.startswith('S_PT_') and k != 'S_PTF'}
    words['S_PTF'] = c.get('S_PTF', None)
    if words['S_PTF'] is None:
        del words['S_PTF']
    body = code(text)
    for base in sorted(set(re.findall(r'\b(S_[A-Z0-9_]+) \+ ', body))):
        if base not in SPANS:
            why.append(f'{base} is used as a range\'s base (`{base} + ...`) and has no span here: give it one')
    spans = []
    for k, v in words.items():
        n = 1
        if k in SPANS:
            try:
                n = SPANS[k][0](c)
            except (KeyError, ValueError) as e:
                why.append(f'{k}\'s span cannot be read: {e}')
        spans.append((v, v + n - 1, k))
        if v + n > FRAME:
            why.append(f'{k} runs to word {v + n - 1}, past the state frame\'s {FRAME}')
    spans.sort()
    for (a0, a1, a), (b0, b1, b) in zip(spans, spans[1:]):
        if b0 <= a1:
            why.append(f'{a} (words {a0}..{a1}) and {b} (words {b0}..{b1}) meet' if a1 > a0 or b1 > b0
                       else f'{a} and {b} are the same word, {a0}')
    facts = dict(flags=len(flags), counters=sum(k.startswith('K_') for k in c), words=len(spans),
                 ranges=sum(k in SPANS for k in words), origins=sum(k.startswith('O_') for k in c), tags=len(tags),
                 top=max((s[1] for s in spans), default=0), kmax=max((v for k, v in c.items() if k.startswith('K_')), default=0))
    return why, facts


def rows(root):
    path = pathlib.Path(root) / FILE
    why, f = check_text(path.read_text(encoding='utf-8'))
    if why:
        print('FAIL BLOCK-WORDS: ' + '; '.join(why))
        return 1
    print(f'PASS BLOCK-WORDS: {f["flags"]} buffer flag masks apart (fields one run of bits, each shift its lowest); '
          f'{f["counters"]} counters K_0..{f["kmax"]} and {f["origins"]} origins each their own; {f["words"]} state '
          f'words and ranges ({f["ranges"]} ranges) apart inside the frame (highest word {f["top"]} of {FRAME}); '
          f'{f["tags"]} entry tag bits apart')
    return 0


# A small table in kernel/block's shape: the train's give-up and the lend, apart.
GOOD = '''pub const DISKS: u64 = 8
const DEVF: u64 = 17
pub const NB: u64 = 512
const HPF: u64 = 128
const PTW: u64 = 40
const S_HDRS: u64 = 5
const S_COUNT: u64 = 16 // the counters
const S_AIOQ: u64 = 30
const S_UNDER: u64 = 40
const S_ORIGIN: u64 = 48
const S_PTF: u64 = 109
const S_GIVES: u64 = 111
const S_LENTWAIT: u64 = 112
const S_LENTCHG: u64 = 113
const S_SCRS: u64 = 128
const S_DEVF: u64 = 160
const S_PT_KIND: u64 = 0
const S_PT_USED: u64 = 1
const B_VALID: u64 = 1
const B_DIRTY: u64 = 2
const B_CLASS_SHIFT: u64 = 6
const B_CLASS: u64 = 448
const B_SN_SHIFT: u64 = 16
const B_SN: u64 = 16711680
const B_CHG: u64 = 16777216
const B_FAILED: u64 = 33554432
const B_LENT: u64 = 268435456
const B_FT_SHIFT: u64 = 32
const B_FT: u64 = 281470681743360
const B_RESV: u64 = 512
pub const K_HITS: u64 = 0
pub const K_GIVEN: u64 = 11
pub const K_LENT: u64 = 12
pub const K_COW: u64 = 13
pub const O_OTHER: u64 = 0
pub const O_DATA: u64 = 7
const EF_OWN: u64 = 1
const EF_LENT: u64 = 2
fn uses() {
    put_st(S_COUNT + K_LENT, 1)
    put_st(S_UNDER + O_DATA, 1)
    let h = st(S_HDRS + 1)
    let s = st(S_SCRS + 2)
    let d = st(S_DEVF + 3 * DEVF)
}
'''


def selftest():
    cases = [
        ('the train and the lend, apart: green', GOOD, True, None),
        ('B_LENT on B_FAILED\'s bit (the merge with no conflict): red',
         GOOD.replace('B_LENT: u64 = 268435456', 'B_LENT: u64 = 33554432'), False, r'B_FAILED and B_LENT share bit 25'),
        ('a flag inside a field: red', GOOD.replace('B_LENT: u64 = 268435456', 'B_LENT: u64 = 65536'), False,
         r'B_LENT and B_SN share bit 16'),
        ('K_LENT on K_GIVEN\'s index: red', GOOD.replace('K_LENT: u64 = 12', 'K_LENT: u64 = 11'), False,
         r'K_LENT and K_GIVEN are the same counter, 11|K_GIVEN and K_LENT are the same counter, 11'),
        ('S_LENTWAIT on S_GIVES\'s word: red', GOOD.replace('S_LENTWAIT: u64 = 112', 'S_LENTWAIT: u64 = 111'), False,
         r'S_GIVES and S_LENTWAIT are the same word, 111|S_LENTWAIT and S_GIVES are the same word, 111'),
        ('a counter reaching S_AIOQ\'s word: red', GOOD.replace('K_COW: u64 = 13', 'K_COW: u64 = 14'), False,
         r'S_COUNT \(words 16\.\.30\) and S_AIOQ \(words 30\.\.30\) meet'),
        ('a word inside the origins\' range: red', GOOD.replace('S_ORIGIN: u64 = 48', 'S_ORIGIN: u64 = 47'), False,
         r'S_UNDER \(words 40\.\.47\) and S_ORIGIN'),
        ('a word inside the disks\' sector frames: red', GOOD.replace('S_LENTCHG: u64 = 113', 'S_LENTCHG: u64 = 130'),
         False, r'S_LENTCHG and S_SCRS|S_SCRS \(words 128\.\.135\) and S_LENTCHG'),
        ('a range to the frame\'s last word: green', GOOD.replace('const DEVF: u64 = 17', 'const DEVF: u64 = 44'), True, None),
        ('a range past the frame: red', GOOD.replace('const DEVF: u64 = 17', 'const DEVF: u64 = 45'), False,
         r'S_DEVF runs to word 519, past the state frame'),
        ('a field of two runs: red', GOOD.replace('B_CLASS: u64 = 448', 'B_CLASS: u64 = 704'), False,
         r'B_CLASS \(0x2c0\) is not one run of bits'),
        ('a shift not its field\'s lowest bit: red', GOOD.replace('B_SN_SHIFT: u64 = 16', 'B_SN_SHIFT: u64 = 15'),
         False, r'B_SN_SHIFT is 15, B_SN\'s lowest bit is 16'),
        ('a range base with no span: red', GOOD.replace('    let d = st(S_DEVF + 3 * DEVF)\n',
                                                        '    let d = st(S_DEVF + 3 * DEVF)\n    let q = st(S_AIOQ + 1)\n'),
         False, r'S_AIOQ is used as a range\'s base'),
        ('a flag that is not a literal: red', GOOD.replace('B_LENT: u64 = 268435456', 'B_LENT: u64 = 1 << 28'), False,
         r'B_LENT is not a literal'),
        ('two origins on one index: red', GOOD.replace('O_DATA: u64 = 7', 'O_DATA: u64 = 0'), False,
         r'O_DATA and O_OTHER are the same origin|O_OTHER and O_DATA are the same origin'),
        ('two entry tags on one bit: red', GOOD.replace('EF_LENT: u64 = 2', 'EF_LENT: u64 = 1'), False,
         r'EF_LENT and EF_OWN share a tag bit'),
        ('an entry tag in the origin\'s byte: red', GOOD.replace('EF_LENT: u64 = 2', 'EF_LENT: u64 = 256'), False,
         r'EF_LENT \(0x100\) is not a tag bit'),
        ('two partition-table words on one index: red', GOOD.replace('S_PT_USED: u64 = 1', 'S_PT_USED: u64 = 0'), False,
         r'same partition-table word, 0'),
        ('a use named in a comment only: green', GOOD.replace('fn uses() {', '// st(S_AIOQ + 1)\nfn uses() {'), True, None),
    ]
    good = 0
    for name, text, want, says in cases:
        why, _f = check_text(text)
        ok = (not why) == want and (says is None or any(re.search(says, w) for w in why))
        good += ok
        print(f'{"PASS" if ok else "FAIL"} BLOCK-WORDS-SELFTEST {name}' + ('' if ok else f': {why}'))
    print(f'block-words-selftest: {good} of {len(cases)} as wanted')
    return 0 if good == len(cases) else 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--selftest']:
        sys.exit(selftest())
    if len(sys.argv) != 2:
        sys.exit('usage: block-words.py ROOT | --selftest')
    sys.exit(rows(sys.argv[1]))
