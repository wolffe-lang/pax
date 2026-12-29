#!/usr/bin/env python3
"""boot/cpu.S's pax_set_pat changes IA32_PAT in the manual's order of steps.

  python3 -I tests/mpx6-cpus.d/pat-order.py ROOT
  python3 -I tests/mpx6-cpus.d/pat-order.py --selftest

A wrong order boots and passes on an emulator, which keeps no caches, and usually on a machine too; so the
steps are read off the source. The Intel 64 and IA-32 SDM volume 3A (253668-093), section 14.12.4, asks for the
TLB entries and, where a memory type's change needs it, the caches to be flushed, and names section 14.11.8's
procedure as one way. Its steps for one processor, and what PAX does for each:

  2, 15  interrupts off throughout         the caller's: pax_ap_main runs before its processor's first STI
  4      CR0.CD set, CR0.NW clear          NW is clear from the boot protocol on
  5      WBINVD
  6, 7   the TLB flushed: a MOV to CR3 when CR4.PGE and CR4.PCIDE are both clear, else by clearing one of them
  9      the change, here WRMSR of IA32_PAT (277H)
  11     both flushed a second time
  12     CR0 as it was

Rows: PAT-ORDER, the routine's effects are these seven and no others, in this order; PAT-CR4, steps 6 and 7's
condition holds: kernel/paging stops on CR4.PGE, and no source names PGE or PCIDE as a bit it sets; PAT-LAST, the
routine lies in .text_cold, which the linker script puts after all other code.
"""
import pathlib
import re
import sys

WANT = ['CR0.CD set', 'WBINVD', 'CR3 reloaded', 'IA32_PAT = v', 'WBINVD', 'CR3 reloaded', 'CR0 as it was']
CD, PGE, PCIDE = 0x40000000, 0x80, 0x20000
WIDE = {'eax': 'rax', 'ecx': 'rcx', 'edx': 'rdx', 'edi': 'rdi'}


def effects(cpu):
    """The routine's effects in order, its registers followed by name."""
    m = re.search(r'^pax_set_pat:\n(.*?)^\s*\.size pax_set_pat', cpu, re.M | re.S)
    if not m:
        return ['no pax_set_pat']
    reg, out = {'rdi': 'v'}, []
    for line in re.sub(r'/\*.*?\*/', '', m[1], flags=re.S).splitlines():
        op, _, rest = line.strip().partition(' ')
        if not op:
            continue
        a = [x.strip().lstrip('%') for x in rest.split(',')]
        a = [WIDE.get(x, x) for x in a]
        if op == '.byte':
            out.append('WBINVD' if a == ['0x0f', '0x09'] else f'bytes {rest.strip()}')
        elif op in ('movq', 'movl') and a[1] == 'cr0':
            v = reg.get(a[0])
            out.append({'cr0|CD': 'CR0.CD set', 'cr0': 'CR0 as it was'}.get(v, f'CR0 = {v}'))
        elif op in ('movq', 'movl') and a[1] == 'cr3':
            v = reg.get(a[0])
            out.append('CR3 reloaded' if v == 'cr3' else f'CR3 = {v}')
        elif op in ('movq', 'movl') and a[1].startswith('cr'):
            out.append(f'{a[1].upper()} written')
        elif op in ('movq', 'movl'):
            reg[a[1]] = a[0] if a[0].startswith(('cr', '$')) else reg.get(a[0])
        elif op == 'orq' and a[0] == f'${CD:#x}':
            reg[a[1]] = f'{reg.get(a[1])}|CD'
        elif op == 'shrq' and a[0] == '$32':
            reg[a[1]] = f'{reg.get(a[1])}>>32'
        elif op == 'wrmsr':
            got = (reg.get('rcx'), reg.get('rax'), reg.get('rdx'))
            out.append('IA32_PAT = v' if got == ('$0x277', 'v', 'v>>32') else f'WRMSR {got}')
        elif op != 'ret':
            out.append(line.strip())
    return out


def bits(sources):
    """Why a MOV to CR3 might not flush every entry: [] when it does."""
    why = []
    if not re.search(r'if cr4\(\) & CR4_PGE != 0 \{\s*panic\.fail\(', sources.get('kernel/paging/paging.lu', '')):
        why.append('kernel/paging does not stop on CR4.PGE')
    for path, text in sorted(sources.items()):
        for name, value in re.findall(r'\bconst (CR4_\w+): u64 = (0x[0-9a-f]+)', text):
            if int(value, 16) & (PGE | PCIDE) and (path, name) != ('kernel/paging/paging.lu', 'CR4_PGE'):
                why.append(f'{path} names {name} {value}')
        if path == 'kernel/paging/paging.lu' and len(re.findall(r'\bCR4_PGE\b', text)) != 2:
            why.append('kernel/paging uses CR4_PGE for more than its check')
    return why


def last(cpu, script):
    """Why the routine might move other code: [] when it is linked after all of it."""
    why = []
    m = re.search(r'^\s*\.section \.text_cold, "ax", @progbits\n\s*\.globl pax_set_pat\n(.*?)\.size pax_set_pat, \. - pax_set_pat\n\s*\.text\n',
                  cpu, re.M | re.S)
    if not m or '.section' in m[1] or re.search(r'^\s*\.text\s*$', m[1], re.M):
        why.append('pax_set_pat is not in .text_cold from its first line to its last')
    code = re.sub(r'/\*.*?\*/', '', script, flags=re.S)
    if not re.search(r'\.text : \{ \*\(\.text \.text\.\*\) \*\(\.text_cold\) \} :text', code):
        why.append('boot/kernel.ld does not put .text_cold last in the text')
    return why


def judge(cpu, sources):
    got = effects(cpu)
    return {'PAT-ORDER': [] if got == WANT else [f'{got}, want {WANT}'], 'PAT-CR4': bits(sources),
            'PAT-LAST': last(cpu, sources['boot/kernel.ld'])}


def read(root):
    files = [*root.glob('kernel/**/*.lu'), *root.glob('boot/*.S'), root / 'boot/kernel.ld']
    return (root / 'boot/cpu.S').read_text(), {str(p.relative_to(root)): p.read_text() for p in files}


def selftest():
    cpu, sources = read(pathlib.Path(__file__).resolve().parents[2])
    paging = 'kernel/paging/paging.lu'
    flush = '        .byte 0x0f, 0x09                /* wbinvd */\n'
    reload = '        movq    %cr3, %rax\n        movq    %rax, %cr3\n'

    def edit(old, new, last=False):
        at = cpu.rfind(old) if last else cpu.find(old, cpu.index('\npax_set_pat:'))
        assert at >= 0, old
        return cpu[:at] + new + cpu[at + len(old):]

    ends = cpu.index('.size pax_set_pat')
    second = cpu.rfind(flush + reload, 0, ends)
    cases = [
        ('as it is', cpu, sources, set()),
        ('no first cache flush', edit(flush, ''), sources, {'PAT-ORDER'}),
        ('no first TLB flush', edit(reload, ''), sources, {'PAT-ORDER'}),
        ('no second flushes', cpu[:second] + cpu[second + len(flush + reload):], sources, {'PAT-ORDER'}),
        ('the TLB before the caches', edit(flush + reload, reload + flush), sources, {'PAT-ORDER'}),
        ('caching left on', edit('orq     $0x40000000, %rax', 'orq     $0x20000000, %rax'), sources, {'PAT-ORDER'}),
        ('caching left off', edit('        movq    %rdi, %cr0\n', ''), sources, {'PAT-ORDER'}),
        ('another register', edit('$0x277', '$0x174'), sources, {'PAT-ORDER'}),
        ('the high half lost', edit('        shrq    $32, %rdx\n', ''), sources, {'PAT-ORDER'}),
        ('WBNOINVD', edit('.byte 0x0f, 0x09', '.byte 0xf3, 0x0f, 0x09'), sources, {'PAT-ORDER'}),
        ('global pages allowed', cpu, sources | {paging: sources[paging].replace('if cr4() & CR4_PGE != 0', 'if false')},
         {'PAT-CR4'}),
        ('among the start-up code', cpu.replace('.section .text_cold, "ax", @progbits', '.text'), sources, {'PAT-LAST'}),
        ('the rest after it too', cpu.replace('. - pax_set_pat\n        .text\n', '. - pax_set_pat\n'), sources, {'PAT-LAST'}),
        ('linked first', cpu, sources | {'boot/kernel.ld': sources['boot/kernel.ld'].replace('*(.text .text.*) *(.text_cold)', '*(.text_cold) *(.text .text.*)')},
         {'PAT-LAST'}),
        ('left to chance', cpu, sources | {'boot/kernel.ld': sources['boot/kernel.ld'].replace(' *(.text_cold) }', ' }')}, {'PAT-LAST'}),
        ('process-context identifiers', cpu, sources | {'kernel/x/x.lu': 'const CR4_PCIDE: u64 = 0x20000\n'}, {'PAT-CR4'}),
    ]
    bad = 0
    for name, c, s, want in cases:
        red = {row for row, why in judge(c, s).items() if why}
        if red != want:
            bad += 1
            print(f'FAIL pat-order selftest: {name}: red {sorted(red)}, want {sorted(want)}')
    if not bad:
        print(f'PASS pat-order selftest: {len(cases)} cases')
    return bad != 0


def main():
    if sys.argv[1:] == ['--selftest']:
        return selftest()
    rows = judge(*read(pathlib.Path(sys.argv[1])))
    for row, why in rows.items():
        print(f'{"FAIL" if why else "PASS"} {row} {"; ".join(why) or "as the manual gives it"}')
    return any(rows.values())


if __name__ == '__main__':
    sys.exit(main())
