"""Observational ownership of the existing image, never installable manifests."""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import json
import re

MARKER = '# observational-package-map-v1'
FIELDS = ('path', 'package', 'input', 'type', 'mode', 'owner', 'group', 'length',
          'sha256', 'target', 'ino', 'nlink', 'devmajor', 'devminor', 'rdevmajor', 'rdevminor')
TYPES = {0o100000: 'file', 0o040000: 'dir', 0o120000: 'symlink', 0o020000: 'char',
         0o060000: 'block', 0o010000: 'fifo', 0o140000: 'socket'}


def literal_string(value):
    # F2 differs from JSON only in its brace escapes for these strings.
    if any((ord(char) < 32 and char not in '\n\r\t') or ord(char) == 127 for char in value):
        raise ValueError('literal-control-byte')
    return json.dumps(value, ensure_ascii=False).replace('{', '{{').replace('}', '}}')


def safe_path(name):
    return (name == '.' or (name and all(part not in ('', '.', '..') for part in name.split('/')))) and not any(
        ord(c) < 32 or ord(c) == 127 or c == '\\' for c in name)


class OwnedRows(dict):
    """A replacement without a placement tag loses ownership, even if bytes equal."""
    def __init__(self, base):
        super().__init__(base)
        self.original = set(base)
        self.claims = {}
        self.surprises = {}
        self.replaced = set()

    def __setitem__(self, name, value):
        super().__setitem__(name, value)
        self.replaced.add(name)
        self.claims.pop(name, None)
        self.surprises.pop(name, None)

    def __delitem__(self, name):
        super().__delitem__(name)
        self.claims.pop(name, None)
        self.surprises.pop(name, None)

    def claim(self, package, source, name):
        self.claims.setdefault(name, []).append((package, source))
        if source.startswith('carried-base:') and name in self and self[name][0] & 0o170000 != 0o040000:
            self.surprises[name] = package

    def place(self, package, source, name, value):
        self[name] = value
        self.claim(package, source, name)

    def assign_carried(self, digest):
        errors = []
        for name, value in self.items():
            if name in self.claims:
                continue
            if name not in self.original or name in self.replaced:
                errors.append('unmapped ' + name)
                continue
            mode = value[0] & 0o170000
            package = None
            if mode == 0o040000:
                package = 'pax-base-files'
            elif name == 'bin/as':
                package = 'pax-carried-as'
            elif name == 'bin/grep':
                package = 'scent'
            elif name in {'usr/share/wolf/' + sample + '.lu' for sample in
                          ('exec', 'fork', 'hello', 'host', 'loop', 'signal', 'spawn', 'std')}:
                package = 'pax-carried-wolf-samples'
            elif name == 'bin/play' or name.startswith('usr/share/tunes/'):
                package = 'pax-play'
            elif name.startswith('usr/share/lupin/'):
                package = 'lupin'
            elif name.startswith('usr/share/scent/'):
                package = 'scent-fixtures'
            elif name in ('usr/bin/cc', 'usr/bin/ld.lld'):
                package = 'lld'
            elif name.startswith('usr/lib/wolf-musl/'):
                package = 'wolf-musl'
            elif name in ('etc/passwd', 'etc/group', 'etc/localtime'):
                package = 'pax-base-files'
            elif name == 'etc/pax-live-login':
                package = 'pax-live'
            if package is None:
                errors.append('unassigned ' + name)
            else:
                self.claim(package, 'carried-base:sha256:' + digest, name)
                if mode != 0o040000:
                    self.surprises[name] = package
        if errors:
            raise ValueError('\n'.join(sorted(errors)))


def place(rows, package, source, name, value):
    """Plain dictionaries remain usable by existing placement unit fixtures."""
    if isinstance(rows, OwnedRows):
        rows.place(package, source, name, value)
    else:
        rows[name] = value


def validate(rows):
    errors = []
    for name in sorted(set(rows) | set(rows.claims)):
        if name not in rows:
            errors.append('extra-map ' + name)
        elif not safe_path(name):
            errors.append('bad-path ' + name)
        elif not rows.claims.get(name):
            errors.append('unmapped ' + name)
        elif len(rows.claims[name]) != 1:
            errors.append('duplicate-owner ' + name)
        else:
            package, source = rows.claims[name][0]
            if not re.fullmatch(r'[a-z0-9][a-z0-9_+.-]{0,127}', package) or not source or any(
                    ord(c) < 32 or ord(c) == 127 for c in source):
                errors.append('bad-tag ' + name)
            mode, uid, gid, data = rows[name]
            if mode & 0o170000 not in TYPES or not 0 <= uid <= 0xffffffff or not 0 <= gid <= 0xffffffff:
                errors.append('bad-metadata ' + name)
            if mode & 0o170000 == 0o120000:
                try:
                    target = data.decode('utf-8')
                    if not target or '\x00' in target:
                        raise ValueError('empty or NUL link')
                except (UnicodeError, ValueError):
                    errors.append('bad-link ' + name)
    if errors:
        raise ValueError('\n'.join(errors))


def records(rows):
    validate(rows)
    result = []
    # tools/distribution-root's unchanged newc writer chooses these inode and device fields.
    for ino, (name, (mode, uid, gid, data)) in enumerate(sorted(rows.items()), 1):
        package, source = rows.claims[name][0]
        kind = TYPES[mode & 0o170000]
        result.append(dict(zip(FIELDS, (name, package, source, kind, mode & 0o7777, uid, gid,
                                       len(data), hashlib.sha256(data).hexdigest(),
                                       data.decode('utf-8') if kind == 'symlink' else '', ino,
                                       2 if kind == 'dir' else 1, 0, 0, 0, 0))))
    return result


def emit(rows, archive, variant):
    """Side outputs only; the archive is never opened for writing here."""
    entries = records(rows)
    stem = archive.with_suffix('')
    with archive.with_suffix('.package-map.tsv').open('w', newline='') as output:
        output.write(MARKER + '\n')
        writer = csv.DictWriter(output, fieldnames=FIELDS, delimiter='\t', lineterminator='\n')
        writer.writeheader()
        writer.writerows(entries)
    directory = Path(str(stem) + '.packages')
    # Refuse stale outputs instead of leaving a removed package's literal behind.
    directory.mkdir(exist_ok=True)
    expected = {entry['package'] + '.pxg' for entry in entries}
    if {path.name for path in directory.iterdir()} - expected:
        raise ValueError('stale-literals ' + str(directory))
    for package in sorted({entry['package'] for entry in entries}):
        files = [entry for entry in entries if entry['package'] == package]
        lines = ['package_map {', '  kind: "observational",', '  schema: 1,',
                 '  package: ' + literal_string(package) + ',',
                 '  variant: ' + literal_string(variant) + ',', '  files: [']
        for entry in files:
            regular = entry['type'] == 'file'
            fields = [('path', literal_string(entry['path'])), ('type', literal_string(entry['type'])),
                      ('mode', str(entry['mode'])), ('owner', str(entry['owner'])),
                      ('group', str(entry['group'])), ('length', str(entry['length'] if regular else 0)),
                      ('sha256', literal_string(entry['sha256'] if regular else '')),
                      ('target', literal_string(entry['target']))]
            lines.append('    file { ' + ', '.join(key + ': ' + value for key, value in fields) + ' },')
        lines += ['  ],', '}']
        text = '\n'.join(lines) + '\n'
        # Each entry is one list node plus eight scalar nodes, with bounded fields.
        if len(text.encode()) > 1048576 or len(files) > 1600 or any(
                len(str(value).encode()) > 65536 for entry in files for value in entry.values()):
            raise ValueError('literal-limit ' + package)
        (directory / (package + '.pxg')).write_text(text)
    with Path(str(stem) + '.carried.tsv').open('w', newline='') as output:
        output.write('# observational carried-base paths; proposed owners, not source-build claims\n')
        writer = csv.writer(output, delimiter='\t', lineterminator='\n')
        writer.writerow(('path', 'proposed-package', 'input'))
        for name, package in sorted(rows.surprises.items()):
            writer.writerow((name, package, rows.claims[name][0][1]))
    counts = Counter(entry['package'] for entry in entries)
    Path(str(stem) + '.package-counts.tsv').write_text(
        '# observational nonempty owners, not meta-packages\npackage\tpaths\n' +
        ''.join(f'{package}\t{count}\n' for package, count in sorted(counts.items())))
