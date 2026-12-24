#!/usr/bin/env python3
"""Check the charge boundary, not how long a virtual CPU takes to get there."""
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])


def body(module, name):
    text = (root / 'kernel' / module / (module + '.lu')).read_text()
    m = re.search(r'^(?:pub )?fn ' + name + r'\([^\n]*\{\n(.*?)^\}', text, re.M | re.S)
    return re.sub(r'//[^\n]*', '', m[1]) if m else ''


def ordered(text, *parts):
    for part in parts:
        _, found, text = text.partition(part)
        if not found:
            return False
    return True


gap = ordered(body('block', 'gap'), 'sched.pause_charge()', 'klock.give_for_call()',
              'scratch.put_word(scratch.OFFLOCK, 1)', 'scratch.put_word(scratch.OFFLOCK, 0)',
              'klock.take_after_call()', 'sched.resume_charge()')
gap = gap and ordered(body('sched', 'pause_charge'), 'checkpoint(c,', 'percpu.ACCT_FROM, NEVER)')
gap = gap and ordered(body('sched', 'resume_charge'), 'percpu.ACCT_FROM) != NEVER',
                      'percpu.ACCT_FROM, now)', 'offset_of(Thread, sysin), now)')
tick = body('sched', 'preempt')
charge = body('sched', 'checkpoint') + body('sched', 'checkpoint_folded')  # px259: checkpoint folds, then its body
step = (ordered(tick, 'offlock()', 'checkpoint(c,', 'eligible()') and
        all(x in charge for x in ('RU_CPU', 'RU_SYS', 'percpu.ACCT_FROM')) and
        not re.search(r'\b(while|for|loop|klock|acquire|mm_take)\b', charge))
asm = (root / 'boot/sched.S').read_text()
slots = re.search(r'^pub const SLOTS: u64 = (\d+)', (root / 'kernel/sched/sched.lu').read_text(), re.M)
layout = slots and re.search(r'^pax_task_birth:\s+\.zero ' + slots[1] + r' \* 8$', asm, re.M)
for row, ok in [('proc-gap', gap), ('proc-checkpoint', step), ('proc-birth-storage', layout)]:
    print('PASS' if ok else 'FAIL', row)
sys.exit(int(not (gap and step and layout)))
