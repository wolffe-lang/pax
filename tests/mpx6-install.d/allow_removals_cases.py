"""Small arm-only images and the approved console contract, shared by host and SSH rows."""
from dataclasses import dataclass

FLAG = '--allow-removals'
BOOT = '--reboot'
CLIENT = 'bin/pxg'
RESCUE = 'usr/lib/pax-recovery/pxg'
CLIENT_RECORD = 'var/lib/paxage/client'
DESKTOP = 'usr/bin/desktop'
COMPONENTS = ('bough', 'hollow', 'horizon')
NAMES = ', '.join(COMPONENTS)
SHIP = b'arm-only fixture; never boot the staged image\n'
H = 'a' * 64
STREAM = 'https://github.com/wolffe-lang/pelt#refs/heads/trunk'
MANIFEST = ('pax-install manifest v1\ncommit old\nkernel -\nrelease -\nfiles -\nsource allow-removals fixture\n'
            'f 0755 0 0 1 - /usr/bin/desktop\n').encode()


def release(build, epoch, kind, pelt, desktop):
    text = f'kernel {build * 40} {H}\nsource-date-epoch {epoch} -\n'
    if kind:
        text += f'image-kind {kind} -\n'
    text += f'pelt {pelt * 40} {H}\n'
    if desktop:
        text += ''.join(f'{name} {pelt * 40} {H}\n' for name in COMPONENTS)
    return text.encode()


def ordered(pelt, rank):
    return f'pax-release-order v1\npelt {pelt * 40} {STREAM} {rank}\n'.encode()


def installed(known=True):
    return {
        'etc/pax-release': release('1', 100, 'dev' if known else '', '2', True),
        'etc/pax-release-order': ordered('2', 20),
        'etc/pax-install/manifest': MANIFEST,
        DESKTOP: SHIP,
        CLIENT: SHIP,
        RESCUE: SHIP,
    }


def record(trial):
    candidate = f'0.6.1 {"d" * 64}' if trial else '-'
    return f'paxage-client 1\nactive 0.6.0 {"c" * 64}\ntrial {candidate}\nattempt 0\nfailed -\n'.encode()


def incoming(variant, kernel, entry):
    if variant == 'bad-newc':
        return None
    rows = {
        'boot/pax': kernel,
        'usr/share/pax-upgrade/entry': entry,
        'etc/pax-release': release('3', 99 if variant == 'older' else 200,
                                   'release' if variant == 'kind' else 'dev', '4', variant != 'missing'),
        'etc/pax-release-order': ordered('4', 19 if variant == 'downgrade' else 20 if variant == 'invalid-order' else 21),
        CLIENT: SHIP,
        RESCUE: SHIP,
    }
    if variant not in ('missing', 'path-only'):
        rows[DESKTOP] = SHIP
    if variant == 'no-client':
        del rows[CLIENT]
    if variant == 'no-rescue':
        del rows[RESCUE]
    if variant == 'empty-rescue':
        rows[RESCUE] = b''
    return rows


@dataclass(frozen=True)
class Case:
    name: str
    variant: str = 'normal'
    args: tuple = ()
    code: int = 0
    said: tuple = ()
    error: str = ''
    receipt: str = 'armed'
    trial: str = ''
    unknown: bool = False


PATH = f'pax-upgrade: arm: path dropped by the new image: /{DESKTOP}'
MISSING = tuple(f'pax-upgrade: arm: component missing from the new image: {n}' for n in COMPONENTS) + (PATH,)
KIND = 'the installed image is development; the new image is release'
OPT = 'pax-upgrade: arm: --allow-removals:'
USAGE = 'arm [--reboot] [--allow-removals]'

CASES = (
    Case('A01-missing-refused', 'missing', code=1, said=MISSING,
         error=f'components missing: {NAMES}; use --allow-removals to go on without them, or the stick', receipt='received'),
    Case('A02-missing-allowed', 'missing', (FLAG,), said=MISSING + (f'{OPT} going on without {NAMES}',)),
    Case('A03-kind-refused', 'kind', code=1, said=(KIND,),
         error=f'{KIND}; use --allow-removals to change image kind, or the stick', receipt='received'),
    Case('A04-kind-allowed', 'kind', (FLAG,), said=(KIND, f'{OPT} going on with a change from development to release')),
    Case('A05-path-only', 'path-only', said=(PATH,)),
    Case('A06-older-refused', 'older', (FLAG,), 1, error='an older image:', receipt='removed'),
    Case('A07-downgrade-refused', 'downgrade', (FLAG,), 1, said=('component downgrade: pelt',),
         error='a component would go back;', receipt='received'),
    Case('A08-efi-space-refused', 'no-space', (FLAG,), 1, error='esp-space: need ', receipt='received'),
    Case('A09-malformed-archive-refused', 'bad-newc', (FLAG,), 1,
         error='the staged archive is not a newc archive PAX reads; removed', receipt='removed'),
    Case('A10-duplicate-consent-usage', args=(FLAG, FLAG), code=2, error=USAGE, receipt='received'),
    Case('A11-protect-client', 'no-client', (FLAG,), 1, error='cannot omit /bin/pxg', receipt='received'),
    Case('A12-protect-recovery-copy', 'no-rescue', (FLAG,), 1,
         error='cannot omit /usr/lib/pax-recovery/pxg', receipt='received'),
    Case('A13-client-on-trial', args=(FLAG,), code=1, error='the package client is on trial;',
         receipt='received', trial='open'),
    Case('A14-client-trial-ended', args=(FLAG,), trial='settled'),
    Case('A15-flags-in-order', args=(FLAG, BOOT)),
    Case('A16-flags-in-reverse-order', args=(BOOT, FLAG)),
    Case('A17-duplicate-reboot-usage', args=(FLAG, BOOT, BOOT), code=2, error=USAGE, receipt='received'),
    Case('A18-unknown-kind', args=(FLAG,), unknown=True,
         said=('the installed image does not say whether it is a development or a release image',)),
    Case('A19-invalid-order-refused', 'invalid-order', (FLAG,), 1,
         error='invalid component order metadata', receipt='received'),
    Case('A20-unreadable-client-state', args=(FLAG,), code=1,
         error='cannot determine the package client trial state', receipt='received', trial='malformed'),
    Case('A21-empty-recovery-copy-refused', 'empty-rescue', (FLAG,), 1,
         error='cannot omit /usr/lib/pax-recovery/pxg', receipt='received'),
)


def messages(case, code, out, err):
    """Return the first mismatch. Diagnostic order and opt-in notice are observable."""
    if code != case.code:
        return f'exit {code}, wanted {case.code}'
    if case.error and case.error not in err:
        return f'missing refusal {case.error!r}'
    at = 0
    expected = case.said + (('pax-upgrade: armed:',) if case.code == 0 else ())
    for word in expected:
        pos = out.find(word, at)
        if pos < 0:
            return f'missing or out-of-order stdout: {word!r}'
        at = pos + len(word)
    if out.count(OPT) != sum(w.startswith(OPT) for w in case.said):
        return 'unexpected or duplicate consent notice'
    if case.code != 0 and 'pax-upgrade: armed:' in out:
        return 'printed an armed verdict on refusal'
    return ''
