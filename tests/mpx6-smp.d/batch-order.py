#!/usr/bin/env python3
"""BATCH-ORDER (pax#722): a page whose local INVLPG is deferred to its batch chunk's flush point has its frame freed
only after this processor has dropped the chunk's translations, and after every other processor has.

  batch-order.py ROOT        the row for a checkout (exit 1 when red)
  batch-order.py --selftest  each clause red and green on synthetic bodies

Read from the code (mm-census.py's function bodies, comments dropped):
  (a) kernel/tlb's `batch_flush` drops a deferred chunk here (`tlbmail.drop_here(`) before it asks the other
      processors (`request(`), and both before its first `frames.free(`;
  (b) `batch_free` frees at once only when the chunk is not deferred (its immediate `frames.free(` is guarded by
      `batch_get(B_DEFER) == 0`);
  (c) kernel/paging's `unmap_run` gives each cleared page to `tlb.batch_page_deferred(` and issues no INVLPG itself.
The runtime half is MEM-FREE-AFTER-DROP (tests/mpx6-smp.d/rows.py), counted by the test build's lock ledger.
"""
import pathlib
import runpy
import sys


def judge(b):
    why = []
    flush = b.get('tlb.batch_flush')
    if flush is None:
        return ['no tlb.batch_flush']
    drop, ask, free = (flush.find(x) for x in ('tlbmail.drop_here(', 'request(', 'frames.free('))
    if drop < 0:
        why.append('batch_flush makes no deferred local drop')
    elif not (0 <= drop < ask < free) or ask < 0 or free < 0:
        why.append('batch_flush does not drop here, then ask the others, then free')
    # each immediate free sits in a block whose `if` asks that the chunk is not deferred (the `if` on its line or the
    # nearest block opened above it)
    lines = b.get('tlb.batch_free', '').split('\n')
    frees = [i for i, l in enumerate(lines) if 'frames.free(' in l]
    guarded = [any('batch_get(B_DEFER) == 0' in l and l.lstrip().startswith('if ') and '{' in l
                   for l in [lines[i]] + [next((lines[j] for j in range(i - 1, -1, -1) if lines[j].rstrip().endswith('{')), '')])
               for i in frees]
    if not frees or not all(guarded):
        why.append('batch_free frees at once without asking whether the chunk is deferred')
    run = b.get('paging.unmap_run')
    if run is None:
        why.append('no paging.unmap_run')
    elif 'tlb.batch_page_deferred(' not in run or 'pax_invlpg(' in run:
        why.append('unmap_run does not leave its INVLPGs to the chunk')
    return why


GOOD = {
    'tlb.batch_flush': 'let n = batch_get(3)\nlet how = tlbmail.drop_here(batch_get(1), first | n - 1)\n'
                       'request(RANGE, first | n - 1, batch_get(1), all)\nwhile k < nf {\nframes.free(batch_get(8 + k))\n}',
    'tlb.batch_free': 'if ipi.count() < 2 && batch_get(B_DEFER) == 0 { frames.free(pa); return }\nbatch_put(8 + n, pa)',
    'paging.unmap_run': 'set_entry(t, i, 0)\ntlb.batch_page_deferred(pml4, va)\ntlb.batch_free(pml4, e1 & ADDR)',
}


def selftest():
    assert not judge(GOOD), judge(GOOD)
    blk = dict(GOOD, **{'tlb.batch_free': 'if ipi.count() < 2 && batch_get(B_DEFER) == 0 {\nframes.free(pa)\nreturn\n}'})
    assert not judge(blk), judge(blk)
    bad = {
        'no local drop (the batch before pax#722)': dict(GOOD, **{'tlb.batch_flush': GOOD['tlb.batch_flush'].replace(
            'let how = tlbmail.drop_here(batch_get(1), first | n - 1)\n', '')}),
        'frees before the drop': dict(GOOD, **{'tlb.batch_flush': 'while k < nf {\nframes.free(x)\n}\n'
                                               'let how = tlbmail.drop_here(p, w)\nrequest(RANGE, w, p, all)'}),
        'asks the others before the local drop': dict(GOOD, **{'tlb.batch_flush': 'request(RANGE, w, p, all)\n'
                                                               'let how = tlbmail.drop_here(p, w)\nframes.free(x)'}),
        'an unguarded immediate free': dict(GOOD, **{'tlb.batch_free': 'if ipi.count() < 2 { frames.free(pa); return }'}),
        'an unguarded free in a block of its own': dict(GOOD, **{'tlb.batch_free': 'if ipi.count() < 2 {\n'
                                                               'lockled.free_deferred(batch_get(B_DEFER))\nframes.free(pa)\nreturn\n}'}),
        'unmap_run flushes itself': dict(GOOD, **{'paging.unmap_run': GOOD['paging.unmap_run'] + '\npax_invlpg(va)'}),
        'unmap_run hands ordinary pages': dict(GOOD, **{'paging.unmap_run': 'tlb.batch_page(pml4, va)'}),
        'no unmap_run': {k: v for k, v in GOOD.items() if k != 'paging.unmap_run'},
    }
    for name, b in bad.items():
        assert judge(b), name
    print(f'PASS BATCH-ORDER-SELFTEST: the drop-ask-free order, the guarded free and the deferred run; '
          f'{len(bad)} negative controls')


def main(argv):
    if argv[1:] == ['--selftest']:
        selftest()
        return 0
    root = pathlib.Path(argv[1])
    lib = runpy.run_path(str(pathlib.Path(__file__).with_name('mm-census.py')))
    fns = lib['functions'](root)
    b = {'.'.join(k): '\n'.join(c for _, c in v[2]) for k, v in fns.items()}
    why = judge(b)
    print(('FAIL' if why else 'PASS') + ' BATCH-ORDER: ' + ('; '.join(why) if why else
          'a deferred chunk is dropped here, then on the others, then its frames freed; nothing deferred is freed at once'))
    return 1 if why else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
