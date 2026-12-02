#!/usr/bin/env python3
"""The Linux bar's take driver (notes/linux-bar.md); its proof is bar-take-selftest.py.

  python3 -I bar-take.py assemble SPEC.json IMAGES.json
  python3 -I bar-take.py images IMAGES.json
  python3 -I bar-take.py run ORDER.json IMAGES.json CPUS.json OUTDIR [--timeout S] [--watch-map JSON] [--deadline-min M]
  python3 -I bar-take.py sameline OUTDIR/boots.tsv

IMAGES.json (the stage writes it): {expected, cmdline, fixtures: {NAME: [smp…]}, families: {F: {kernel, images: [{kernel_file,
sha256, label, build, clone, iso: {FIXTURE: path}}]}}}; kernel is pax-release, pax-native, linux or linux-pv.
CPUS.json (the host's): {house, cpu_word, pv_cpu_word, smp: {N: {pin, topology}}}.

`assemble` writes IMAGES.json from SPEC.json ({plan, kernels: bar-build.sh's OUT, vmlinuz, linux_label, cmdline,
expected, fixtures: {NAME: {cpio, smp: […]}}, out}): each PAX family image's kernel and each Linux family image's own
copy of the pinned kernel in an ISO for each fixture a cell of the plan boots it with (tools/mkimage with SMP-BUILD's
configuration; linux-image.sh): the rest are never written.

`images` (LB-IMAGES): every image's build and clone directories distinct from every other image's; each kernel file's
sha256 now the one recorded when it was built; each ISO's /boot/pax, read back with xorriso, that file's bytes; a PAX
image's label naming that digest. Exit 0, 1 red.

`run` boots ORDER.json's boots in order, one at a time: build.py (`--end halt` for PAX, `poweroff` for Linux; each
vCPU pinned per CPUS.json, the harness on its housekeeping CPUs, the topology explicit, `-cpu` the posture's word),
then rows.py --kind build --bar holding the boot to its label and posture. Each boot's rows go to SERIAL.rows; one
line a boot is printed (`bar-take: boot I of T …`), never a row's own FAIL line, so a void boot reads as a void boot
and the take's verdict is bar.py's. Writes OUTDIR/boots.tsv in bar.py's form. --deadline-min M: no boot starts after M
minutes (a whole-host hold is bounded); those not started are named and bar.py reads them as not run. Exit 0 when the
boots ran or were named not run, 2 on a usage or input error.

`sameline` (LB-SAMELINE): at each processor count, every boot's QEMU command line (SERIAL.meta's `cmd:`) the same
once the ISO's path, the serial's, the monitor's pipe and `-monitor none` are set aside; a linux-pv boot is compared
with the other linux-pv boots only (its `-cpu` differs by design). Exit 0, 1 red.
"""
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def xorriso_extract(iso, dest):
    subprocess.run(['xorriso', '-osirrox', 'on', '-indev', str(iso), '-extract', '/boot/pax', str(dest)],
                   check=True, capture_output=True)


def check_images(images, extract=xorriso_extract):
    """LB-IMAGES: (problems, said) for IMAGES.json's dict."""
    why, said, seen = [], [], {}
    for fam, fd in images['families'].items():
        for k, im in enumerate(fd['images']):
            tag = f'{fam} image {k}'
            for what in ('build', 'clone'):
                d = im.get(what)
                if not d:
                    continue
                d = os.path.realpath(d)
                if d in seen:
                    why.append(f'{tag} shares its {what} directory {d} with {seen[d]}')
                seen[d] = f'{tag}\'s {what}'
            kf = im['kernel_file']
            if not os.path.exists(kf):
                why.append(f'{tag}: no kernel file {kf}')
                continue
            now = sha256(kf)
            if now != im['sha256']:
                why.append(f'{tag}: {kf} is sha256 {now} now, {im["sha256"]} when it was built (overwritten)')
            if fd['kernel'].startswith('pax') and not im.get('label', '').startswith(f'pax:{im["sha256"]}'):
                why.append(f'{tag}: label {im.get("label")} does not name sha256 {im["sha256"]}')
            for fix, iso in sorted(im['iso'].items()):
                with tempfile.TemporaryDirectory() as td:
                    out = pathlib.Path(td) / 'pax'
                    try:
                        extract(iso, out)
                        got = sha256(out)
                    except (OSError, subprocess.CalledProcessError) as e:
                        why.append(f'{tag} {fix}: cannot read /boot/pax from {iso}: {e}')
                        continue
                if got != im['sha256']:
                    why.append(f'{tag} {fix}: {iso} boots sha256 {got}, the image\'s kernel is {im["sha256"]}')
                else:
                    said.append(f'{tag} {fix}')
    return why, said


def normalize(cmd, iso, serial):
    toks = shlex.split(cmd)
    out, skip = [], 0
    for i, t in enumerate(toks):
        if skip:
            skip -= 1
            continue
        if t == '-monitor' and i + 1 < len(toks):
            skip = 1
            continue
        t = t.replace(str(iso), 'ISO').replace(str(serial), 'SERIAL')
        out.append(t)
    return out


def sameline(tsv):
    """LB-SAMELINE: [(row line, red)] for each processor count."""
    base = pathlib.Path(tsv).parent
    groups = {}
    for line in pathlib.Path(tsv).read_text().splitlines():
        if not line.strip():
            continue
        i, fam, kernel, image, smp, name, _rc = line.split('\t')
        meta = base / f'{name}.meta'
        m = re.search(r'^cmd: (.*)$', meta.read_text(errors='replace'), re.M) if meta.exists() else None
        iso = re.search(r'file=([^,\s]+),format=raw,media=cdrom', m[1].replace('\\,', ',')) if m else None
        key = (int(smp), 'pv' if kernel == 'linux-pv' else 'bar')
        groups.setdefault(key, []).append((i, fam, None if m is None else
                                           normalize(m[1], iso[1] if iso else '\0', base / name)))
    out = []
    for (n, g), boots in sorted(groups.items()):
        missing = [i for i, _f, toks in boots if toks is None]
        first = next((b for b in boots if b[2] is not None), None)
        diff = [(i, f) for i, f, toks in boots if toks is not None and toks != first[2]] if first else []
        what = 'the paravirtual cell\'s' if g == 'pv' else 'the bar\'s'
        if missing or diff:
            why = []
            if missing:
                why.append(f'no SERIAL.meta command line for boot {", ".join(missing[:3])}')
            if diff:
                i, f = diff[0]
                a = first[2]
                b = next(t for j, _f, t in boots if j == i)
                d = [x for x in b if x not in a][:3] + [f'(not {x})' for x in a if x not in b][:3]
                why.append(f'boot {i} ({f}) differs from boot {first[0]} ({first[1]}): {" ".join(d)}')
            out.append((f'FAIL LB-SAMELINE smp={n}: {what} boots: {"; ".join(why)}', True))
        else:
            out.append((f'PASS LB-SAMELINE smp={n}: {what} {len(boots)} boots on one QEMU line: '
                        f'{" ".join(first[2]) if first else ""}', False))
    return out


PAX_CONF = ('timeout: 0\n/PAX\n    protocol: limine\n    path: boot():/boot/pax\n'
            '    module_path: boot():/boot/initramfs.cpio\n    cmdline: quiet nonet pax.nobeep pax.nomarks\n')


def assemble(spec):
    """IMAGES.json from SPEC: each PAX family image's kernel (bar-build.sh's OUT/kernels/F-K/image.json) and each Linux
    family image's own copy of the pinned kernel, in an ISO for each fixture (PAX: tools/mkimage with SMP-BUILD's
    configuration; Linux: linux-image.sh), each ISO a file of its own."""
    plan = json.loads(pathlib.Path(spec['plan']).read_text())
    out = pathlib.Path(spec['out'])
    (out / 'iso').mkdir(parents=True, exist_ok=True)
    conf = out / 'pax-limine.conf'
    conf.write_text(PAX_CONF)
    root = HERE.parent.parent
    # only the ISOs the plan's cells boot: a cell of B boots at N boots images 0..B-1 (mod the family's images), each
    # with the fixture that serves N
    fix_of = {n: f for f, fx in spec['fixtures'].items() for n in fx['smp']}
    need = {}
    for c in plan['cells']:
        imgs = plan['families'][c['family']].get('images', 3)
        for b in range(min(c['boots'], imgs)):
            need.setdefault((c['family'], b), set()).add(fix_of[c['smp']])
    fams = {}
    for fam, fd in plan['families'].items():
        ims = []
        for k in range(fd.get('images', 3)):
            if fd['kernel'].startswith('pax'):
                rec = json.loads((pathlib.Path(spec['kernels']) / f'{fam}-{k}' / 'image.json').read_text())
                im = {'kernel_file': rec['kernel_file'], 'sha256': rec['sha256'], 'build': rec['build'],
                      'clone': rec['clone'], 'label': f'pax:{rec["sha256"]}:{rec["commit"]}', 'iso': {}}
            else:
                d = out / 'linux' / f'{fam}-{k}'
                d.mkdir(parents=True, exist_ok=True)
                kf = d / 'vmlinuz'
                shutil.copyfile(spec['vmlinuz'], kf)
                im = {'kernel_file': str(kf), 'sha256': sha256(kf), 'build': str(d), 'clone': None,
                      'label': spec['linux_label'], 'iso': {}}
            for fix, fx in spec['fixtures'].items():
                if fix not in need.get((fam, k), set()):
                    continue
                iso = out / 'iso' / f'{fam}-{k}-{fix}.iso'
                if fd['kernel'].startswith('pax'):
                    cmd = [str(root / 'tools/mkimage'), '--conf', str(conf), '--add', fx['cpio'], 'initramfs.cpio',
                           im['kernel_file'], str(iso)]
                else:
                    cmd = [str(HERE / 'linux-image.sh'), im['kernel_file'], fx['cpio'], spec['cmdline'], str(iso)]
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
                im['iso'][fix] = str(iso)
            ims.append(im)
        fams[fam] = {'kernel': fd['kernel'], 'images': ims}
    return {'expected': spec['expected'], 'cmdline': spec['cmdline'],
            'fixtures': {f: fx['smp'] for f, fx in spec['fixtures'].items()}, 'families': fams}


def run_take(order, images, cpus, outdir, timeout=300, watch=None, deadline=None):
    outdir = pathlib.Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    fixture_of = {n: f for f, ns in images['fixtures'].items() for n in ns}
    for b in order:  # every ISO the order needs, before the first boot
        im = images['families'][b['family']]['images'][b['image']]
        iso = im['iso'].get(fixture_of.get(b['smp'], ''))
        if not iso or not os.path.exists(iso) or str(b['smp']) not in cpus['smp']:
            print(f'bar-take: boot {b["i"]} ({b["family"]} image {b["image"]} at {b["smp"]}) has no image or CPUs',
                  file=sys.stderr)
            return 2
    tsv = outdir / 'boots.tsv'
    tsv.write_text('')
    burn = next((w.split(',')[0] for w in (watch or {}).values() if w and w != 'none'), None)  # the plant
    subprocess.Popen(['taskset', '-c', burn, 'sh', '-c', 'while :; do :; done']) if burn else None
    t0 = time.monotonic()
    for b in order:
        if deadline is not None and time.monotonic() - t0 > deadline * 60:
            # a whole-host hold is bounded: no boot starts past the deadline, and those never started are named (bar.py
            # reads them as not run: LB-ORDER and LB-CELLS red, never a shorter take scored as whole)
            print(f'bar-take: the deadline of {deadline:g} min passed at {(time.monotonic() - t0) / 60:.1f} min: boots '
                  f'{b["i"]} to {order[-1]["i"]} not run', flush=True)
            break
        fam = images['families'][b['family']]
        im = fam['images'][b['image']]
        kernel, n = fam['kernel'], b['smp']
        linux = kernel.startswith('linux')
        iso = im['iso'][fixture_of[n]]
        c = cpus['smp'][str(n)]
        word = cpus['pv_cpu_word'] if kernel == 'linux-pv' else cpus['cpu_word']
        serial = outdir / f'boot-{b["i"]:03d}-{b["family"]}-{b["image"]}-{n}.log'
        boot = [sys.executable, '-I', '-B', str(HERE / 'build.py'), 'bios', str(n), str(timeout),
                '-' if linux else im['kernel_file'], iso, str(serial), '--end', 'poweroff' if linux else 'halt',
                '--pin', c['pin'], '--house', cpus['house'], '--topology', c['topology'], '--qemu', '-cpu', '--qemu', word]
        s0 = time.monotonic()
        with open(f'{serial}.boot', 'w') as f:
            rb = subprocess.run(boot, stdout=f, stderr=subprocess.STDOUT).returncode
        rows = [sys.executable, '-I', '-B', str(HERE / 'rows.py'), str(serial), '--kind', 'build', '--smp', str(n),
                '--expected', images['expected'], '--kernel', 'linux' if linux else 'pax', '--bar', '--label', im['label'],
                '--pin-cpus', c['pin'], '--house', cpus['house'], '--host-cpus', str(len(set(c['pin'].split(','))))]
        if linux:
            rows += ['--cmdline', images['cmdline'], '--posture', 'kvm' if kernel == 'linux-pv' else 'nokvm',
                     '--threads', c['topology'].split(',')[2]]
        if watch and str(n) in watch:
            rows += ['--watch', watch[str(n)]]
        r = subprocess.run(rows, capture_output=True, text=True)
        pathlib.Path(f'{serial}.rows').write_text(r.stdout + r.stderr)
        rc = r.returncode if rb == 0 else (r.returncode or 1)
        reds = sorted(set(re.findall(r'^FAIL (\S+)', r.stdout, re.M)))
        with tsv.open('a') as f:
            f.write(f'{b["i"]}\t{b["family"]}\t{kernel}\t{b["image"]}\t{n}\t{serial.name}\t{rc}\n')
        print(f'bar-take: boot {b["i"]} of {len(order)} ({b["family"]} image {b["image"]} at {n}): '
              f'{"counted" if rc == 0 else "not counted: " + (", ".join(reds) or f"the boot ended {rb}")}, '
              f'{time.monotonic() - s0:.1f} s, {(time.monotonic() - t0) / 60:.1f} min in', flush=True)
    return 0


def main():
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    if args[0] == 'images' and len(args) == 2:
        why, said = check_images(json.loads(pathlib.Path(args[1]).read_text()))
        if why:
            print(f'FAIL LB-IMAGES images: {why[0]}')
            for w in why[1:8]:
                print(f'INFO LB-IMAGES images: {w}')
            return 1
        print(f'PASS LB-IMAGES images: {len(said)} ISOs, each booting the kernel file its image was built with, '
              f'every build and clone directory its own')
        return 0
    if args[0] == 'assemble' and len(args) == 3:
        images = assemble(json.loads(pathlib.Path(args[1]).read_text()))
        pathlib.Path(args[2]).write_text(json.dumps(images, indent=1) + '\n')
        n = sum(len(im['iso']) for fd in images['families'].values() for im in fd['images'])
        print(f'bar-take: {n} ISOs of {len(images["families"])} families in {args[2]}')
        return 0
    if args[0] == 'sameline' and len(args) == 2:
        res = sameline(args[1])
        for line, _red in res:
            print(line)
        return 1 if any(red for _l, red in res) or not res else 0
    if args[0] == 'run' and len(args) >= 5:
        order, images, cpus = (json.loads(pathlib.Path(p).read_text()) for p in args[1:4])
        timeout, watch, deadline, rest = 300, None, None, args[5:]
        while rest:
            if rest[0] == '--timeout' and len(rest) > 1:
                timeout, rest = int(rest[1]), rest[2:]
            elif rest[0] == '--watch-map' and len(rest) > 1:
                watch, rest = json.loads(rest[1]), rest[2:]
            elif rest[0] == '--deadline-min' and len(rest) > 1:
                deadline, rest = float(rest[1]), rest[2:]
            else:
                sys.exit(f'bar-take: not an option: {rest[0]}')
        return run_take(order, images, cpus, args[4], timeout, watch, deadline)
    sys.exit(__doc__)


if __name__ == '__main__':
    sys.exit(main())
