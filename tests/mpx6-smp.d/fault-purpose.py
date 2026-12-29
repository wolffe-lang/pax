#!/usr/bin/env python3
# tests/mpx6-smp.d/fault-purpose.py — pax#901: a failed command is a fault of the journals on the volumes it
# touched, not of every journal on its disk. kernel/block counts it in each such device's D_JFAULTS, once, where the
# command finished; kernel/journal compares its own device's count with the one it read at its load. Which reads are
# no journal's is decided by why they were made (a purpose given down to `request`), and a file's reader may say so
# only from a closed list of callers. One row:
#   FAULT-PURPOSE, from the sources (comments stripped):
#     the word     D_JFAULTS is device word 41, outside every other word's span (tests/mpx6-journal.d/layout.py's
#                  record); raised by `fault` alone, by one, held at FAULTS_MAX; nothing else writes it (no live
#                  reset: a new record starts at 0, as every word of one does).
#     the sites    `request` (R), `flush` (F) and `reap` (Q) each call `failed_command` once, on the failure path,
#                  for every failed command (no condition but the failure), after the ordinary books; R with the
#                  device-absolute extent, F as a FLUSH of the disk, Q with the extent the command was handed (words 1
#                  and 2) before its entries or buffers are settled. No other caller.
#     the charge   `failed_command` takes a write first: `d` and every claimed device of the disk it touched
#                  (`touches`: by the difference of the starts, never an end's sum), every claimed one when the
#                  extent is not inside the disk; then a FLUSH: the disk and every claimed device on it; then a read:
#                  `d` alone, unless RP_CHECKED_PLAN, RP_FILE_PAYLOAD or RP_RAW. Only that disk's records are walked.
#     the purposes `request`, `rw_checked` and `cached` take `purpose: u64` (no bool is left); RP_CHECKED_PLAN is
#                  given by `get_for_plan` alone, RP_FILE_PAYLOAD by `payload_block` and `read_data_run`, RP_RAW by
#                  `rw` and `rw_pages`; at Q a read is RP_RAW only from a chain whose first entry is O_RAW, and
#                  RP_FILE_PAYLOAD only from the cache's own queue with its data flag (AIO_DATA).
#     the queue    B_RQ is enqueued by `prefetch`, its buffer's flags B_DATA first, and (pax#970) by `lookup`, a read's
#                  metadata, its flags 0 first; `launch` never joins the two in one request, so AIO_DATA tells a
#                  reader's read from a journal's. The chain reads only for
#                  `raw_start` (the one `ch_put` whose op is not a constant, tagged O_RAW).
#     the callers  a regular file's reader alone, who asks: block.payload_block in kernel/ext2's `pget` only, `pget`
#                  in `span_at` only, `span_at(…, true)` in `payload_span` only (`rspan` passes false),
#                  ext2.payload_span in kernel/volume's `payload_span` only, volume.payload_span in kernel/tree's
#                  `span` and `vfill` only, block.read_data_run in kernel/tree's `fill_run` only; ext2's mutators
#                  (`wspan`, `xw_tail`) and `target` never read through `pget` or `payload_span`. Every .lu file
#                  under kernel/ is searched, test kernels too.
#     the journal  `load` keeps block.journal_errors(dev); `failed` compares block.journal_errors(jw(v, J_DEV)) and
#                  FAULTS_MAX; neither names disk_of. `journal_errors` reads D_JFAULTS and no D_ERRORS.
#   fault-purpose.py ROOT        the row for a checkout (exit 1 when red)
#   fault-purpose.py --selftest  the row green on this checkout's sources, then red on each of 21 plants made in
#                                them (a plant whose anchor is gone is a selftest failure too)
import importlib.util, pathlib, re, sys

FN = re.compile(r'^(?:pub )?fn (\w+)\s*\(')


def code(text):
    """The text without its comments (`//` to the line's end, outside a string)."""
    out = []
    for line in text.splitlines():
        cut, quoted = len(line), False
        for i, ch in enumerate(line):
            if ch == '"':
                quoted = not quoted
            elif not quoted and line.startswith('//', i):
                cut = i
                break
        out.append(line[:cut])
    return '\n'.join(out)


def functions(text):
    """{name: body} of every top-level function (its lines to the first `}` at column 0), comments stripped."""
    out, name, body = {}, None, []
    for line in code(text).splitlines():
        m = FN.match(line)
        if name is None and m:
            name, body = m[1], [line]
            continue
        if name is not None:
            body.append(line)
            if line == '}':
                out[name] = '\n'.join(body)
                name = None
    return out


def flat(s):
    return ' '.join(s.split())


def ordered(fns, name, *markers):
    """None, or why `name`'s body lacks `markers` in that order."""
    rest = flat(fns.get(name, ''))
    if not rest:
        return f'no fn {name}'
    for m in markers:
        if m not in rest:
            return f'{name}: expected {m!r} in order'
        rest = rest.split(m, 1)[1]
    return None


def sites(fns, pattern, skip=()):
    """The functions whose bodies match `pattern` (a regex), but for the names in `skip`."""
    return sorted(n for n, b in fns.items() if n not in skip and re.search(pattern, b))


def calls(body, callee):
    """The argument texts of each call of `callee(` in `body`."""
    out = []
    for m in re.finditer(r'(?<![\w.])' + re.escape(callee) + r'\(', body):
        i, depth, start = m.end(), 1, m.end()
        while i < len(body) and depth:
            depth += {'(': 1, ')': -1}.get(body[i], 0)
            i += 1
        out.append(flat(body[start:i - 1]))
    return out


def layout_module(root):
    path = root / 'tests/mpx6-journal.d/layout.py'
    spec = importlib.util.spec_from_file_location('journal_layout', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(texts, layout):
    """texts: {path under kernel/: source}. The faults found (empty when green)."""
    bad = []
    block = texts['block/block.lu']
    B = functions(block)
    J = functions(texts['journal/journal.lu'])
    X = functions(texts['ext2/ext2.lu'])
    V = functions(texts['volume/volume.lu'])
    T = functions(texts['tree/tree.lu'])
    src = code(block)

    # the word
    errs = []
    dev = layout.constants(src, 'D_', errs)
    if dev.get('D_JFAULTS') != 41:
        bad.append('D_JFAULTS is not device word 41')
    else:
        spans = {'D_TYPE': 2, 'D_UUID': 2, 'D_NAME': (dev['NAME_MAX'] + 7) // 8, 'D_STEM': 2}
        layout.record(dev, 'D_', 'DW', 'DPF', spans, 'device', errs)
    bad += [e for e in errs if 'D_JFAULTS' in e or 'device word' in e]
    writes = re.findall(r'\b(?:put_dw|bump_dw)\(\s*\w+\s*,\s*D_JFAULTS\b', src)
    if len(writes) != 1 or sites(B, r'\bput_dw\(\s*\w+\s*,\s*D_JFAULTS\b') != ['fault']:
        bad.append(f'D_JFAULTS written {len(writes)} times or outside `fault`')
    why = ordered(B, 'fault', 'let n = dw(d, D_JFAULTS)', 'if n != FAULTS_MAX {', 'put_dw(d, D_JFAULTS, n + 1)')
    if why:
        bad.append(why)
    if 'FAULTS_MAX: u64 = 0xffffffffffffffff' not in flat(src):
        bad.append('FAULTS_MAX is not the largest count')

    # the sites
    if sites(B, r'(?<![\w.])failed_command\(', skip=('failed_command',)) != ['flush', 'reap', 'request']:
        bad.append('failed_command is not called by request, flush and reap alone: '
                   + ', '.join(sites(B, r'(?<![\w.])failed_command\(', skip=('failed_command',))))
    for name in ('request', 'flush', 'reap'):
        n = len(calls(B.get(name, ''), 'failed_command'))
        if n != 1:
            bad.append(f'{name} calls failed_command {n} times')
    for why in (ordered(B, 'request', 'let s = waited(disk, r)', 'bump_dw(x, D_ERRORS, 1)',
                        'if purpose == RP_CHECKED_PLAN && op == vblk.T_IN {', 'bump_dw(x, D_PLAN_READ_ERRORS, 1)',
                        'if s != vblk.S_OK { failed_command(d, op, dw(d, D_START) + sector, n, purpose) return neg(EIO)'),
                ordered(B, 'flush', 'let s = waited(disk, r)', 'if s != vblk.S_OK { bump_dw(disk, D_ERRORS, 1) '
                        'failed_command(disk, vblk.T_FLUSH, 0, 0, RP_REQUIRED) return neg(EIO)'),
                ordered(B, 'reap', 'let s = waited(disk, f)', 'bump_dw(x, D_ERRORS, 1)',
                        'if s != vblk.S_OK { let why = if chain && own == O_RAW { RP_RAW } else if !chain && '
                        'rd(f + AIO_DATA * 8) != 0 { RP_FILE_PAYLOAD } else { RP_REQUIRED } '
                        'failed_command(d, op, rd(f + 8), rd(f + 16), why) } if chain { ch_reaped(f, s == vblk.S_OK)',
                        'while i < n {')):
        if why:
            bad.append(why)

    # the charge
    for why in (ordered(B, 'failed_command', 'let disk = dw(d, D_DISK)', 'if op == vblk.T_OUT {', 'fault(d)',
                        'let inside = n != 0 && n <= cap && at <= cap - n', 'var x = disk',
                        'while x < disk + DPD && x < count() {',
                        'if x != d && claimed(x) && (!inside || touches(x, at, n)) { fault(x) }', 'return',
                        'if op == vblk.T_FLUSH {', 'fault(disk)', 'var y = disk + 1',
                        'while y < disk + DPD && y < count() {', 'if claimed(y) { fault(y) }', 'return',
                        'if op == vblk.T_IN && (purpose == RP_CHECKED_PLAN || purpose == RP_FILE_PAYLOAD || '
                        'purpose == RP_RAW) { return }', 'fault(d)'),
                ordered(B, 'touches', 'let s = dw(x, D_START)',
                        'if at >= s { at - s < dw(x, D_SECTORS) } else { s - at < n }')):
        if why:
            bad.append(why)
    if re.search(r'\bat\s*\+\s*n\b|\bs\s*\+\s*dw\(', B.get('touches', '') + B.get('failed_command', '')):
        bad.append('an end computed by a sum in touches or failed_command')

    # the purposes
    if re.search(r'\bplan_read\b', src):
        bad.append('a plan_read bool is left in kernel/block')
    for name, sig in (('request', 'purpose: u64) -> u64 {'), ('rw_checked', 'purpose: u64) -> u64 {'),
                      ('cached', 'purpose: u64) -> u64 {')):
        if sig not in flat(B.get(name, '')).split('\n')[0]:
            bad.append(f'{name} does not take purpose: u64')
    allowed = {'RP_CHECKED_PLAN': {'get_for_plan', 'request', 'failed_command'},
               'RP_FILE_PAYLOAD': {'payload_block', 'read_data_run', 'reap', 'failed_command'},
               'RP_RAW': {'rw', 'rw_pages', 'reap', 'failed_command'}}
    for const, names in allowed.items():
        got = set(sites(B, r'\b' + const + r'\b'))
        if got - names:
            bad.append(f'{const} given by {", ".join(sorted(got - names))}')
    for name, want in (('get_for_plan', 'cached(d, blk, bsize, false, RP_CHECKED_PLAN)'),
                       ('payload_block', 'cached(d, blk, bsize, true, RP_FILE_PAYLOAD)'),
                       ('data_block', 'cached(d, blk, bsize, true, RP_REQUIRED)'),
                       ('get', 'cached(d, blk, bsize, false, RP_REQUIRED)'),
                       ('rw', 'rw_checked(O_RAW, d, op, sector, n, pa, RP_RAW)'),
                       ('rw_as', 'rw_checked(o, d, op, sector, n, pa, RP_REQUIRED)')):
        if want not in flat(B.get(name, '')):
            bad.append(f'{name} does not read as {want}')
    rr = calls(B.get('read_data_run', ''), 'request')
    if len(rr) != 1 or not rr[0].endswith(', RP_FILE_PAYLOAD'):
        bad.append(f'read_data_run\'s request is not RP_FILE_PAYLOAD: {rr}')
    rp = calls(B.get('rw_pages', ''), 'request')
    if len(rp) != 1 or not rp[0].endswith(', RP_RAW'):
        bad.append(f'rw_pages\'s request is not RP_RAW: {rp}')

    # the queue
    if sorted(sites(B, r'\benqueue\(\s*\w+\s*,\s*B_RQ\s*\)')) != ['lookup', 'prefetch']:
        bad.append('B_RQ enqueued outside prefetch and lookup')
    for name, flags in (('prefetch', 'B_DATA'), ('lookup', '0')):
        why = ordered(B, name, f'put_hw(v, H_FLAGS, {flags})', 'enqueue(v, B_RQ)')
        if why:
            bad.append(why)
    if 'hw(nx, H_FLAGS) & B_DATA == hw(pick, H_FLAGS) & B_DATA' not in flat(B.get('launch', '')):
        bad.append('launch joins file data and metadata in one request')
    constant_ops = {'vblk.T_OUT', 'vblk.T_FLUSH', 'OP_MARK'}
    for name, body in B.items():
        for args in calls(body, 'ch_put'):
            parts = [a.strip() for a in args.split(',')]
            if name == 'ch_put' or len(parts) < 9:
                continue
            if parts[1] not in constant_ops and (name != 'raw_start' or parts[8] != 'O_RAW << 8'):
                bad.append(f'{name} appends op {parts[1]} to a chain (only raw_start, tagged O_RAW, may read)')

    # the callers
    want = {'block.payload_block(': [('ext2/ext2.lu', 'pget')],
            'block.read_data_run(': [('tree/tree.lu', 'fill_run')],
            'ext2.payload_span(': [('volume/volume.lu', 'payload_span')],
            'volume.payload_span(': [('tree/tree.lu', 'span'), ('tree/tree.lu', 'vfill')]}
    found = {k: [] for k in want}
    for path, text in sorted(texts.items()):
        for name, body in functions(text).items():
            for k in want:
                if k in body:
                    found[k].append((path, name))
    for k in want:
        if sorted(found[k]) != sorted(want[k]):
            bad.append(f'{k[:-1]} called by {found[k]}, only {want[k]} may')
    if sites(X, r'(?<![\w.])pget\(', skip=('pget',)) != ['span_at']:
        bad.append('pget called outside span_at: ' + ', '.join(sites(X, r'(?<![\w.])pget\(', skip=('pget',))))
    trues = sorted(n for n, b in X.items() for a in calls(b, 'span_at') if a.endswith('true'))
    if trues != ['payload_span']:
        bad.append(f'span_at(…, true) in {trues}, only payload_span may')
    if [a.split(',')[-1].strip() for a in calls(X.get('rspan', ''), 'span_at')] != ['false']:
        bad.append('rspan does not read through dget')
    why = ordered(X, 'span_at', 'let a = if payload { pget(v, blk) } else { dget(v, blk) }')
    if why:
        bad.append(why)
    for name in ('wspan', 'xw_tail', 'target'):
        if re.search(r'\bpget\(|span_at\([^)]*true\)|payload_span\(', X.get(name, '')):
            bad.append(f'{name} reads a block it changes or a path as payload')

    # the journal
    for why in (ordered(J, 'load', 'put_jw(v, J_DEVICE_ERRS, block.journal_errors(dev))'),
                ordered(J, 'failed', 'let now = block.journal_errors(jw(v, J_DEV))',
                        '(now != jw(v, J_DEVICE_ERRS) || now == block.FAULTS_MAX)', 'abort(v)'),
                ordered(B, 'journal_errors', 'dw(d, D_JFAULTS)')):
        if why:
            bad.append(why)
    for name in ('load', 'failed'):
        if 'disk_of' in J.get(name, ''):
            bad.append(f'journal {name} names disk_of')
    if 'D_ERRORS' in B.get('journal_errors', ''):
        bad.append('journal_errors reads D_ERRORS')
    return bad


def sources(root):
    k = root / 'kernel'
    return {str(p.relative_to(k)): p.read_text() for p in sorted(k.rglob('*.lu'))}


PLANTS = (
    ('a disk_of baseline', 'journal/journal.lu', 'block.journal_errors(dev))', 'block.journal_errors(block.disk_of(dev)))'),
    ('no R charge', 'block/block.lu',
     '        failed_command(d, op, dw(d, D_START) + sector, n, purpose) // pax#901: R, once, outside the books\' loop\n', ''),
    ('no F charge', 'block/block.lu', '        failed_command(disk, vblk.T_FLUSH, 0, 0, RP_REQUIRED) // pax#901: F\n', ''),
    ('no Q charge', 'block/block.lu', '        failed_command(d, op, rd(f + 8), rd(f + 16), why)\n', ''),
    ('the cache\'s own failed write let go', 'block/block.lu', '        failed_command(d, op, rd(f + 8), rd(f + 16), why)\n',
     '        if chain || op != vblk.T_OUT { failed_command(d, op, rd(f + 8), rd(f + 16), why) }\n'),
    ('a chain\'s home write let go', 'block/block.lu', '        failed_command(d, op, rd(f + 8), rd(f + 16), why)\n',
     '        if !(chain && own == O_MWRITE) { failed_command(d, op, rd(f + 8), rd(f + 16), why) }\n'),
    ('a chain read of any origin let go', 'block/block.lu', 'if chain && own == O_RAW { RP_RAW }', 'if chain { RP_RAW }'),
    ('a write let go as a read', 'block/block.lu',
     '    if op == vblk.T_IN && (purpose == RP_CHECKED_PLAN', '    if (purpose == RP_CHECKED_PLAN'),
    ('a partition write charged to itself alone', 'block/block.lu',
     'if x != d && claimed(x) && (!inside || touches(x, at, n)) {', 'if x != d && claimed(x) && touches(x, at, n) && d != disk {'),
    ('a live reset', 'block/block.lu', 'pub fn release(d: u64) {\n    if present(d) {\n',
     'pub fn release(d: u64) {\n    if present(d) {\n        put_dw(d, D_JFAULTS, 0)\n'),
    ('no saturation', 'block/block.lu', '    if n != FAULTS_MAX {\n        put_dw(d, D_JFAULTS, n + 1)\n    }\n',
     '    put_dw(d, D_JFAULTS, n + 1)\n'),
    ('the word aliased into the name', 'block/block.lu', 'const D_JFAULTS: u64 = 41', 'const D_JFAULTS: u64 = 40'),
    ('a stale clustered read', 'block/block.lu', 'max_sectors(d), RP_FILE_PAYLOAD)', 'max_sectors(d), RP_REQUIRED)'),
    ('a mutator reading payload', 'ext2/ext2.lu',
     '    let a = block.data_block(vw(v, V_DEV), blk, bs(v))\n', '    let a = block.payload_block(vw(v, V_DEV), blk, bs(v))\n'),
    ('a slow link read as payload', 'ext2/ext2.lu', '        let (src, c) = rspan(v, ino, done, k - done)\n',
     '        let (src, c) = payload_span(v, ino, done, k - done)\n'),
    ('a kernel read of a file let go', 'ext2/ext2.lu', '    span_at(v, ino, off, want, false)\n', '    span_at(v, ino, off, want, true)\n'),
    ('an end by a sum', 'block/block.lu', 'if at >= s { at - s < dw(x, D_SECTORS) } else { s - at < n }',
     'at < s + dw(x, D_SECTORS) && s < at + n'),
    ('a metadata read queued', 'block/block.lu', '    put_hw(v, H_FLAGS, B_DATA)\n    enqueue(v, B_RQ)\n',
     '    put_hw(v, H_FLAGS, 0)\n    enqueue(v, B_RQ)\n'),
    ('a lookup queued as file data', 'block/block.lu', '    put_hw(v, H_FLAGS, 0)\n    enqueue(v, B_RQ)\n',
     '    put_hw(v, H_FLAGS, B_DATA)\n    enqueue(v, B_RQ)\n'),
    ('a lookup joined to file data', 'block/block.lu', ' && hw(nx, H_FLAGS) & B_DATA == hw(pick, H_FLAGS) & B_DATA {', ' {'),
    ('the journal reading the disk\'s books', 'block/block.lu', '    dw(d, D_JFAULTS)\n}',
     '    dw(d, D_ERRORS) - dw(d, D_PLAN_READ_ERRORS)\n}'),
)


def selftest(root):
    layout = layout_module(root)
    texts = sources(root)
    bad = []
    green = check(texts, layout)
    if green:
        bad.append('this checkout red: ' + '; '.join(green))
    for name, path, old, new in PLANTS:
        if texts[path].count(old) != 1:
            bad.append(f'plant {name!r}: its anchor is not in {path} exactly once')
            continue
        planted = dict(texts)
        planted[path] = texts[path].replace(old, new)
        if not check(planted, layout):
            bad.append(f'plant {name!r} was not refused')
    return bad


def main(argv):
    if len(argv) == 2 and argv[1] == '--selftest':
        root = pathlib.Path(__file__).resolve().parents[2]
        bad = selftest(root)
        for b in bad:
            print('fault-purpose selftest: FAIL ' + b)
        print(f'fault-purpose selftest: {"FAIL" if bad else "ok"} (green here, {len(PLANTS)} plants each refused)')
        return 1 if bad else 0
    if len(argv) != 2:
        print('usage: fault-purpose.py ROOT | --selftest', file=sys.stderr)
        return 2
    root = pathlib.Path(argv[1])
    bad = check(sources(root), layout_module(root))
    if bad:
        for b in bad:
            print('FAIL FAULT-PURPOSE: ' + b)
        return 1
    print('PASS FAULT-PURPOSE: a failed command a fault of the volumes it touched, counted once at R, F and Q; '
          'reads let go only for a plan, a file\'s reader (closed caller list) or a raw node; the journal reads its own device')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
