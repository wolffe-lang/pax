#!/usr/bin/env python3
"""bar-take.py's own proof (notes/linux-bar.md): LB-IMAGES on synthetic images (an extractor that reads an "ISO" as the
kernel it holds), and LB-SAMELINE on synthetic SERIAL.meta command lines. No QEMU, no xorriso, no kernel.

  python3 -I tests/mpx6-smp.d/bar-take-selftest.py
"""
import importlib.machinery
import importlib.util
import json
import pathlib
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
TAKE = HERE / 'bar-take.py'
cases = []


def case(name):
    def add(fn):
        cases.append((name, fn))
        return fn
    return add


def load():
    loader = importlib.machinery.SourceFileLoader('bar_take', str(TAKE))
    spec = importlib.util.spec_from_loader('bar_take', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def fake_extract(iso, dest):
    """Each synthetic ISO is a small file whose first line names the kernel file it holds."""
    shutil.copyfile(pathlib.Path(iso).read_text().splitlines()[0], dest)


def images(td, bt, share=None, overwrite=None, wrong_iso=None, label=None):
    fams = {}
    for fam, kernel in (('P', 'pax-release'), ('P2', 'pax-release'), ('L', 'linux'), ('L2', 'linux')):
        ims = []
        for k in range(3):
            d = td / fam / str(k)
            (d / 'build').mkdir(parents=True)
            kf = d / 'build' / ('kmain_console.elf' if kernel.startswith('pax') else 'vmlinuz')
            kf.write_bytes(f'{kernel} kernel {"" if kernel == "linux" or kernel == "linux-pv" else fam + str(k)}'.encode())
            sha = bt.sha256(kf)
            isos = {}
            for fix in ('F4', 'F16'):
                iso = d / f'{fix}.iso'
                iso.write_text(f'{kf}\n')
                isos[fix] = str(iso)
            ims.append({'kernel_file': str(kf), 'sha256': sha, 'build': str(d / 'build'),
                        'clone': str(d / 'clone') if kernel.startswith('pax') else None, 'iso': isos,
                        'label': f'pax:{sha}:{"c" * 40}' if kernel.startswith('pax') else 'linux:6.12|#1'})
        fams[fam] = {'kernel': kernel, 'images': ims}
    if share:
        fams['P2']['images'][0]['build'] = fams['P']['images'][0]['build']
    if overwrite:
        pathlib.Path(fams['P']['images'][1]['kernel_file']).write_bytes(b'another build wrote here')
    if wrong_iso:
        pathlib.Path(fams['L']['images'][2]['iso']['F16']).write_text(fams['P']['images'][0]['kernel_file'] + '\n')
    if label:
        fams['P2']['images'][2]['label'] = 'pax:' + 'e' * 64
    return {'expected': '-', 'cmdline': '-', 'fixtures': {'F4': [1, 4], 'F16': [8, 16]}, 'families': fams}


@case('images: twelve images, each its own directories and kernel: LB-IMAGES green')
def _(td, bt):
    why, said = bt.check_images(images(td, bt), extract=fake_extract)
    return None if not why and len(said) == 24 else f'why {why[:2]}, {len(said)} ISOs read (24)'


@case('images: a family built into another\'s directory (the shared build directory): red')
def _(td, bt):
    why, _ = bt.check_images(images(td, bt, share=True), extract=fake_extract)
    return None if any('P2 image 0 shares its build directory' in w for w in why) else f'why {why[:2]}'


@case('images: a kernel file overwritten after it was recorded: red')
def _(td, bt):
    why, _ = bt.check_images(images(td, bt, overwrite=True), extract=fake_extract)
    return None if any('P image 1' in w and 'overwritten' in w for w in why) else f'why {why[:2]}'


@case('images: a Linux ISO that boots a PAX kernel: red')
def _(td, bt):
    why, _ = bt.check_images(images(td, bt, wrong_iso=True), extract=fake_extract)
    return None if any(w.startswith('L image 2 F16:') and 'boots sha256' in w for w in why) else f'why {why[:2]}'


@case('images: a PAX label naming another digest: red')
def _(td, bt):
    why, _ = bt.check_images(images(td, bt, label=True), extract=fake_extract)
    return None if any('P2 image 2: label' in w for w in why) else f'why {why[:2]}'


LINE = ("cmd: qemu-system-x86_64 -machine q35 -cpu max -m 256M -accel kvm -nographic -monitor none -parallel none "
        "-nic none -no-reboot -device isa-debug-exit\\,iobase=0xf4\\,iosize=0x04 "
        "-drive file={iso}\\,format=raw\\,media=cdrom\\,readonly=on -boot d -vga none -serial file:{serial} {mon}"
        "-smp {n},sockets=1,cores={n},threads=1 -m 2048 -name lb\\,debug-threads=on -cpu {cpu}\n")


def take(td, boots):
    lines = []
    for i, (fam, kernel, n, extra) in enumerate(boots, 1):
        name = f'boot-{i:03d}-{fam}-0-{n}.log'
        iso = td / f'{fam}-{n}.iso'
        mon = f'-monitor pipe:{td / name}.mon ' if kernel.startswith('pax') else ''
        cpu = 'max' if kernel == 'linux-pv' else 'max\\,kvm=off'
        if extra != 'nometa':
            (td / f'{name}.meta').write_text(LINE.format(iso=iso, serial=td / name, mon=mon, n=n, cpu=cpu).replace(
                '-m 2048', '-m 2048' + (' ' + extra if extra else '')))
        lines.append(f'{i}\t{fam}\t{kernel}\t0\t{n}\t{name}\t0\n')
    (td / 'boots.tsv').write_text(''.join(lines))
    return td / 'boots.tsv'


def rows(res):
    return {(line.split()[0], line.split()[2].rstrip(':')) for line, _red in res}


@case('sameline: PAX (halted through the monitor) and Linux (powered off) on one line at each N, the paravirtual '
      'cell on its own: green')
def _(td, bt):
    res = bt.sameline(take(td, [('P', 'pax-release', 4, ''), ('L', 'linux', 4, ''), ('P2', 'pax-release', 4, ''),
                                ('L', 'linux', 16, ''), ('Lpv', 'linux-pv', 16, ''), ('P', 'pax-release', 16, '')]))
    want = {('PASS', 'smp=4'), ('PASS', 'smp=16')}
    return None if rows(res) == want and len(res) == 3 else f'got {[l for l, _ in res]}'


@case('sameline: one boot with another memory size: LB-SAMELINE red, naming the difference')
def _(td, bt):
    res = bt.sameline(take(td, [('P', 'pax-release', 8, ''), ('L', 'linux', 8, '-m 4096')]))
    red = [l for l, r in res if r]
    return None if red and 'boot 2 (L) differs' in red[0] and '4096' in red[0] else f'got {[l for l, _ in res]}'


@case('sameline: a boot with no command line recorded: red')
def _(td, bt):
    res = bt.sameline(take(td, [('P', 'pax-release', 1, ''), ('L', 'linux', 1, 'nometa')]))
    red = [l for l, r in res if r]
    return None if red and 'no SERIAL.meta command line for boot 2' in red[0] else f'got {[l for l, _ in res]}'



STUB_BUILD = """import pathlib, sys, time
time.sleep(float(sys.argv[3]) / 100)
pathlib.Path(sys.argv[6]).write_text('BENCH DONE')
"""
STUB_ROWS = """import json, pathlib, sys
pathlib.Path(sys.argv[1] + '.lb.json').write_text(json.dumps({'counted': True}))
print('PASS LB-LABEL smp=1: a stub')
"""


def run_stub(td, bt, deadline):
    """bar-take's run over three boots, build.py and rows.py stubbed beside it (each boot TIMEOUT/100 s)."""
    (td / 'build.py').write_text(STUB_BUILD)
    (td / 'rows.py').write_text(STUB_ROWS)
    bt.HERE = td
    iso = td / 'a.iso'
    iso.write_text('x')
    images = {'expected': '-', 'cmdline': '-', 'fixtures': {'F4': [1]},
              'families': {'P': {'kernel': 'pax-release', 'images': [{'kernel_file': 'k', 'label': 'l', 'iso': {'F4': str(iso)}}]}}}
    cpus = {'house': '16,17', 'cpu_word': 'max', 'pv_cpu_word': 'max', 'smp': {'1': {'pin': '2', 'topology': '1,1,1'}}}
    order = [{'i': i, 'family': 'P', 'kernel': 'pax-release', 'image': 0, 'smp': 1} for i in (1, 2, 3)]
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = bt.run_take(order, images, cpus, td / 'take', timeout=50, watch=None, deadline=deadline)
    return rc, buf.getvalue(), (td / 'take' / 'boots.tsv').read_text().splitlines()


@case('run: three boots, no deadline: three boots run and listed')
def _(td, bt):
    rc, out, tsv = run_stub(td, bt, None)
    return None if rc == 0 and len(tsv) == 3 else f'exit {rc}, {len(tsv)} boots listed: {out[-300:]}'


@case('run: a deadline passed after the first boot: no boot started after it, the rest named not run')
def _(td, bt):
    rc, out, tsv = run_stub(td, bt, 0.004)
    ok = rc == 0 and len(tsv) == 1 and 'the deadline of 0.004 min passed' in out and 'boots 2 to 3 not run' in out
    return None if ok else f'exit {rc}, {len(tsv)} boots listed: {out[-300:]}'

bad = 0
for k, (name, fn) in enumerate(cases):
    with tempfile.TemporaryDirectory() as td:
        try:
            why = fn(pathlib.Path(td), load()) if TAKE.exists() else 'no bar-take.py'
        except Exception as e:  # a case that cannot run is red, by name
            why = f'{type(e).__name__}: {e}'
    if why:
        bad += 1
        print(f'FAIL BAR-TAKE-SELFTEST {name}: {why}')
    else:
        print(f'PASS BAR-TAKE-SELFTEST {name}')
print(f'bar-take-selftest: {len(cases) - bad} of {len(cases)} cases as expected')
sys.exit(1 if bad else 0)
