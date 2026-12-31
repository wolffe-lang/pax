#!/usr/bin/env python3
"""Attach reviewed protection descriptions to every explicit masking site."""
import json
from pathlib import Path
import sys

rows = json.loads(Path(sys.argv[1]).read_text())
protection = {
 'kmsg': 'kernel log ring records, sequence and length publication; writer and reader wakeup state',
 'bootlog': 'persistent console bytes, length and checksum; mark/seal publication',
 'bootmark': 'CMOS selector/data transaction and boot-stage record',
 'clock': 'counter extension: previous, elapsed, fraction and rollover diagnostics',
 'dhcp': 'client counters, receive-message staging and lease file publication',
 'fstab': 'writeback pass, tree/volume/block cache and flush counters',
 'keys': 'reader allocation/lifetime, keyboard identities, each keyboard\'s keys down and per-reader event rings',
 'mouse': 'reader allocation/lifetime, pointer identities and per-reader event rings',
 'net': 'device poll and check-before-block receive state',
 'netd': 'loopback peek/deliver/done transaction and protocol wakeups',
 'pci': 'configuration-address port plus configuration-data port transaction',
 'sched': 'current thread, slot lifetimes, FIFO links, waits and switch publication',
 'screen': 'parser, back/front grids, dirty bounds, batch ownership, pointer and answer queue',
 'serial': 'UART output and shared serial-log length/bytes before screen output',
 'sync': 'primitive only: local IF state, not inter-processor mutual exclusion',
 'user': 'shutdown sequencing and shared end-command state',
 'xhci': 'controller/slot/endpoint records, ring publication, completion and buffer lifetime',
}
xhci = {
 'page':'physical-frame allocation for controller DMA',
 'raw_flush':'raw-report ring snapshot before logging outside the masked section',
 'command':'command enqueue or completion observation around scheduler waits',
 'control':'control transfer enqueue or completion observation around scheduler waits',
 'control_k':'control transfer enqueue or completion observation around scheduler waits (control, and a hub\'s own requests)',
 'pointer':'mouse registration shared with the interrupt path',
 'configure':'device endpoint publication shared with event handling',
 'drive_storage':'publish a probed unit and its partition map under the kernel lock using private CPU scratch',
 'bulk':'polled bulk transfer and ring completion state',
 'bulk_start':'pax#849: a storage bulk TD queued: its ring entries and doorbell, the first of its two steps',
 'bulk_poll':'pax#849: a storage bulk TD observed: the event drain and its completion, the second of its two steps',
 'command_now':'polled command ring and completion state',
 'control_now':'polled control transfer and completion state',
 'discard_allocations':'controller-owned frames and slot allocation rollback',
 'detach':'unlink/stop device records before freeing their DMA buffers',
 'ask_recover':'revision 14: a waiter\'s hub request read and the hub pipe\'s owner word cleared around the commands that recover ep0',
}
locks = {
 'console':'whole kernel log lines, NOT every console or screen access',
 'heap':'heap free lists, page descriptors, class allocation and mappings',
 'net':'network rings, DMA descriptors, counters and transmit staging',
 'arp':'neighbor cache, pending queues and shared ARP composition frame',
 'ip':'IP identification, transmit frame and loopback queue',
 'icmp':'echo request state and error-rate limiter',
 'udp':'socket records, rings and shared UDP composition frame',
 'tcp':'connection/listener/time-wait tables, timers and transmit frame',
 'frames':'free-frame bitmaps, search hint, free and promised counts, inside frames.alloc, alloc_below, free, charge, uncharge, alloc_promised and free_promised only (rank 22, the innermost: its holder takes nothing and waits for nothing)',
}
import re
result = []
for kind, path, line, fn, code in rows:
    if kind not in ('irq-save','lock'):
        continue
    module = Path(path).parts[1]
    if kind == 'lock' and module == 'clock' and 'sync.acquire(counter_lock())' in code:
        what = protection['clock']
        need = 'leaf clock word before the device sample through publication; never wait or log inside it'
    elif kind == 'lock':
        m = re.search(r'sync\.acquire\(sync\.(\w+)\(', code)
        what = locks[m[1]] if m else 'test lock/counter selected by the scheduling witness'
        need = 'retain atomic exclusion; make every competing access use the same lock and enforce lock order'
    elif module.startswith('kmain_') or module in ('heapthreads','pax_tour','schedtest'):
        what = 'boot/test orchestration: spawn/await, snapshots or final halt; no secondary CPU currently enters it'
        need = 'boot CPU owns initialization; test snapshots need all-CPU quiescence, not just local IF clear'
    elif module == 'ipi' and fn == 'stop_others':
        what = 'the end or a panic asking every other processor to stop: interrupts off from the first mailbox write to the bound'
        need = 'none beyond it: the end holds the kernel lock; a panic may not, and its STOP is best effort, bounded, never waited past'
    elif module == 'tlb' and fn == 'lock':
        what = ('a space\'s mm word or the shootdown\'s word taken (a shootdown request takes the latter, its asker holding the kernel lock '
                'or the space\'s mm word, checked by name): interrupts off from the first try to the unlock, the spin answering this '
                'processor\'s mailbox on every turn')
        need = ('none beyond it: no tick may switch this processor to another thread with a request out or a word held; a holder of '
                'either word may wait for this processor\'s answer, which the spin gives; unlock restores the saved RFLAGS')
    elif module == 'tlb' and fn == 'batch_begin':
        what = 'one processor-local bounded batch: PTE invalidations and retained frames, through the final shootdown answer'
        need = 'kernel lock or space mm word first; disable local scheduling for the whole batch, answer mailboxes, free only after every target answers, and restore the original flags at the end'
    elif module == 'sched' and fn == 'mm_wait_free':
        what = ('a memory call\'s entry waiting off the kernel lock for a busy mm word: interrupts off while it watches the holder '
                'processor\'s give count (or a reserver leaving its processor), answering this processor\'s mailbox, to a bound')
        need = ('none beyond it: neither the kernel lock nor any mm word is held (checked); the wait reads no process area, and the '
                'retake under the kernel lock runs every check again')
    elif module == 'execctx' and fn == 'begin':
        what = 'one processor-owned unpublished exec context, checked non-nested and interrupt-disabled for its whole non-scheduling lifetime'
        need = 'kernel lock before preparation/publication; distinct build word before memory-only islands; release every mm word before kernel-lock retakes; no global scratch survives a gap'
    elif module == 'block' and fn == 'gap':
        what = ('pax#849: a call\'s wait for a disk off the kernel lock, at a clean point: interrupts off again after '
                'its spin, OFFLOCK cleared and the kernel lock taken back with no interrupt in between')
        need = ('none beyond it: the spin ran with interrupts on and no kernel lock, mm word or file-system state held; the '
                'retake (klock.take_after_call) follows at once and the disk is pumped under it')
    elif module == 'elf' and fn == 'copy_gap':
        what = ('pax#849: exec\'s private build word given back between copy chunks with an IF-clear RFLAGS (each '
                'one saved under the kernel lock is): interrupts stay off')
        need = 'none beyond it: the kernel lock is held here; the word is taken again after the gap and the caller revalidated'
    elif module == 'klock' and fn == 'halt_given_back':
        what = 'the end on CPU 0: the kernel lock given back before its last HLT, with no interrupt in between'
        need = 'none beyond it: IF stays clear for good (the halt); the others take the lock as it is given back'
    else:
        what = protection[module]
        if module == 'xhci': what = xhci[fn]
        need = 'big kernel lock first; then an owner lock/lifetime protocol covering IRQ and thread callers'
        if module == 'user' and fn == 'pax_user_thread':
            what = 'the kernel lock given back before the first IRETQ to ring 3, with no interrupt in between'
            need = 'none beyond it: IF stays clear only until that IRETQ; the exclusion is the kernel lock itself'
        if module == 'sync': need = 'keep IF save on the invoking stack; callers must separately exclude remote CPUs'
    result.append({'site':f'{path}:{line}', 'function':fn, 'protection':what, 'needed':need})
print(json.dumps(result, indent=2))
