"""Every CI job runs on a pinned runner image, never a moving label (pax#474).

GitHub moved `ubuntu-latest` from Ubuntu 24.04 to 26.04 underneath the
workflow in November 2026: glibc 2.39 became 2.43, gcc 13.3 became 15.2 and
apt's QEMU 8.2.2 became 10.2.1, job by job as runners were handed out. A
pelt linked against glibc 2.43 asks PAX for TCGETS2, which PAX refuses until
#448, and never prints its prompt. Linux jobs use Ubuntu 24.04 on either
runner. A newer image is a change to IMAGES and the workflow together, made
on purpose and measured, never one the label makes for us.

    python3 -I tests/ci-runners.py [WORKFLOW]   every job's runner selection
    python3 -I tests/ci-runners.py --runner     and the plan job's image
    python3 -I tests/ci-runners.py --image LABEL  the selected runner's image
    python3 -I tests/ci-runners.py --selftest   the check's own proof

Rows (one word names each, so a plant's record can be held to it by name):
  runner/<job>       the job can only use its pinned image family
  runner/plan-binding, runner/route/<job>, runner/no-extra-consumers
                     the single trusted plan output, only for heavy jobs
  runner/pool-binding, runner/pool/<job>, runner/no-extra-pool
                     the switch for the project's own runners: the planner
                     alone reads it, beside the pull request's head
                     repository, and only the sixteen KVM suites can follow
                     it, each by its own name, else the standard image
  runner/workflows   ci.yml is the only workflow, so no job goes unchecked
  runner/image       the current runner matches the image its label promises:
                     /etc/os-release's ID and VERSION_ID and the hosted
                     runner's $ImageOS when set.
"""
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github/workflows'

# The two hosted labels, pinned to the same Ubuntu image.
LINUX = 'ubuntu-24.04'
LARGER = 'pax-runner'
# The jobs that name another label, and why. macos-run boots the
# linux-built ISO with Homebrew's QEMU, which moves with Homebrew whatever
# the image; pinning its image is a change of its own.
PINNED = {'macos-run': 'macos-latest'}
# What a label's runner must report: os-release ID and VERSION_ID, and the
# hosted image's $ImageOS.
IMAGES = dict.fromkeys((LINUX, LARGER), ('ubuntu', '24.04', 'ubuntu24'))


HEAVY = ('mpx5-yew', 'mpx5-screen', 'mpx6-install')
FROM_PLAN = '${{ needs.plan.outputs.heavy_runner }}'
# The jobs that may move to the project's own runners (tools/ci-plan's pool_runner; off unless a variable says on).
# Their label names no image: what such a runner carries is not checked here or in the job yet.
POOL = ('mpx5-users', 'mpx5-users-ahci', 'mpx5-pelt', 'mpx5-jobs', 'mpx5-den', 'mpx6-staged', 'mpx4-ready',
        'mpx6-disktools', 'mpx4-unix', 'mpx5-lupin', 'mpx5-slots', 'mpx5-trace', 'mpx6-bootlog',
        'mpx4-console-net', 'mpx6-nvme', 'mpx4-tcp')


def from_pool(job):
    """The one runs-on a job of POOL has: the planner's runner when its list names this job, else standard."""
    return ("${{ contains(fromJSON(needs.plan.outputs.pool_suites), '%s')"
            " && fromJSON(needs.plan.outputs.pool_runner) || '%s' }}" % (job, LINUX))


IMAGE_STEP = '''      - name: verify the selected Ubuntu image
        env:
          PAX_SELECTED_RUNNER: ${{ needs.plan.outputs.heavy_runner }}
        run: python3 -I tests/ci-runners.py --image "$PAX_SELECTED_RUNNER"'''


def job_blocks(text):
    """Each job and its indented block in the workflow's jobs map."""
    body = text.split('\njobs:\n', 1)[1]
    return [(m[1], m[2]) for m in re.finditer(
        r'^  ([A-Za-z0-9_-]+):[ \t]*\n((?:(?:    .*|[ \t]*)\n)*)', body, re.M)]


def selector(block):
    names = re.findall(r'^    runs-on:[ \t]*(.*?)[ \t]*$', block, re.M)
    return names[0] if len(names) == 1 else None


def check_jobs(text):
    """Image-family checks; check_route holds the opt-in to its exact wiring."""
    rows = []
    for job, block in job_blocks(text):
        label = selector(block)
        want = (LINUX, FROM_PLAN) if job in HEAVY else (from_pool(job),) if job in POOL else (PINNED.get(job, LINUX),)
        ok = label in want
        rows.append((ok, '%s runner/%s runs-on %s%s' % (
            'PASS' if ok else 'FAIL', job, label or '(none)',
            '' if ok else ', expected %s (only pinned images are allowed)' % ' or '.join(want))))
    return rows


def check_route(text):
    """One planner input/output, exactly three consumers, no bypass or extra label."""
    blocks = dict(job_blocks(text))
    plan = blocks.get('plan', '')
    plan_step = plan.partition('      - name: the plan\n')[2]
    bindings = (
        '        id: plan',
        '          EVENT: ${{ github.event_name }}',
        '          PAX_CI_REF: ${{ github.ref }}',
        '          PAX_LARGE_RUNNER: ${{ vars.PAX_LARGE_RUNNER }}',
        '        run: tools/ci-plan --github-output "$GITHUB_OUTPUT"',
    )
    binding = (selector(plan) == LINUX and text.count('vars.PAX_LARGE_RUNNER') == 1
               and '      heavy_runner: ${{ steps.plan.outputs.heavy_runner }}' in plan.splitlines()
               and all(line in plan_step.splitlines() for line in bindings))
    cases = [('plan-binding', binding, 'plan reads the switch and trusted context on standard Ubuntu')]
    for job in HEAVY:
        block = blocks.get(job, '')
        steps = re.split(r'(?=^      - )', block, flags=re.M)
        second = [line for line in steps[2].splitlines()
                  if line.strip() and not line.lstrip().startswith('#')] if len(steps) >= 3 else []
        expected_steps = (len(steps) >= 3 and steps[1].startswith('      - uses: actions/checkout@')
                          and second == IMAGE_STEP.splitlines())
        route = (selector(block) == FROM_PLAN and '    needs: [plan, runner-packages]' in block.splitlines()
                 and re.search(r"(?m)^    if: .*contains\(fromJSON\(needs\.plan\.outputs\.suites\), '%s'\)" % job, block) is not None
                 and expected_steps)
        cases.append(('route/' + job, route, 'uses only the plan output and verifies the selected image first'))
    extra = sorted(job for job, block in blocks.items() if job not in HEAVY
                   and 'needs.plan.outputs.heavy_runner' in block)
    cases.append(('no-extra-consumers', not extra, 'extra consumers: ' + (' '.join(extra) or 'none')))
    return [(ok, '%s runner/%s %s' % ('PASS' if ok else 'FAIL', name, detail)) for name, ok, detail in cases]


def check_pool(text):
    """The switch is read once, by the planner, beside the head repository; the sixteen alone use its answer."""
    blocks = dict(job_blocks(text))
    plan = blocks.get('plan', '')
    step = plan.partition('      - name: the plan\n')[2].splitlines()
    binding = (selector(plan) == LINUX and text.count('vars.PAX_POOL_') == 2
               and all('      %s: ${{ steps.plan.outputs.%s }}' % (o, o) in plan.splitlines()
                       for o in ('pool_runner', 'pool_suites'))
               and all(line in step for line in (
                   '          PAX_POOL_RUNNERS: ${{ vars.PAX_POOL_RUNNERS }}',
                   '          PAX_POOL_SUITES: ${{ vars.PAX_POOL_SUITES }}',
                   '          PAX_REPOSITORY: ${{ github.repository }}',
                   '          PAX_HEAD_REPOSITORY: ${{ github.event.pull_request.head.repo.full_name }}')))
    cases = [('pool-binding', binding, 'the planner reads the switch and the head repository on standard Ubuntu')]
    for job in POOL:
        block = blocks.get(job, '')
        cases.append(('pool/' + job, selector(block) == from_pool(job) and block.count('.outputs.pool_') == 2
                      and '    needs: [plan, runner-packages]' in block.splitlines(),
                      'follows the planner by its own name, else ' + LINUX))
    extra = sorted(job for job, block in blocks.items() if job not in POOL + ('plan',)
                   and ('.outputs.pool_' in block or 'pax-pool' in block or 'self-hosted' in block))
    cases.append(('no-extra-pool', not extra, 'extra consumers: ' + (' '.join(extra) or 'none')))
    return [(ok, '%s runner/%s %s' % ('PASS' if ok else 'FAIL', name, detail)) for name, ok, detail in cases]


def check_workflows(names):
    others = sorted(n for n in names if n != 'ci.yml')
    return (not others, '%s runner/workflows %s' % (
        'FAIL' if others else 'PASS',
        'not checked here: ' + ' '.join(others) if others else 'ci.yml is the only workflow'))


def os_release(path):
    fields = {}
    try:
        text = Path(path).read_text()
    except OSError:
        return fields
    for line in text.splitlines():
        k, sep, v = line.partition('=')
        if sep and not line.startswith('#'):
            fields[k.strip()] = v.strip().strip('"')
    return fields


def check_image(label, release, image_os, image_version):
    want_id, want_version, want_image_os = IMAGES[label]
    got = os_release(release)
    ok = got.get('ID') == want_id and got.get('VERSION_ID') == want_version and \
        image_os in (None, want_image_os)
    return (ok, '%s runner/image %s %s, ImageOS %s, ImageVersion %s; %s wants %s %s, ImageOS %s' % (
        'PASS' if ok else 'FAIL', got.get('ID'), got.get('VERSION_ID'), image_os or '(unset)',
        image_version or '(unset)', label, want_id, want_version, want_image_os))


def selftest():
    """Each row says FAIL where it should and PASS where it should, on
    fixtures: a workflow with a pinned, a moving, a missing and an excepted
    runs-on, and the two images' os-release files."""
    d = ROOT / 'tests/ci-runners.d'
    flow = ('name: t\non: push\njobs:\n'
            '  pinned:\n    runs-on: ubuntu-24.04\n    steps:\n      - run: true\n\n'
            '  # a comment between jobs\n'
            '  moving:\n    needs: pinned\n    runs-on: ubuntu-latest\n'
            '  newer:\n    runs-on: ubuntu-26.04  \n'
            '  called:\n    uses: ./.github/workflows/other.yml\n'
            '  macos-run:\n    runs-on: macos-latest\n')
    want = {'pinned': True, 'moving': False, 'newer': False, 'called': False, 'macos-run': True}
    got = {line.split()[1][len('runner/'):]: ok for ok, line in check_jobs(flow)}
    cases = [('jobs', got == want, '%s' % got)]
    cases.append(('workflows', check_workflows(['ci.yml'])[0] and
                  not check_workflows(['ci.yml', 'other.yml'])[0], ''))
    wired = '''name: t
on: push
jobs:
  plan:
    runs-on: ubuntu-24.04
    outputs:
      heavy_runner: ${{ steps.plan.outputs.heavy_runner }}
    steps:
      - name: the plan
        id: plan
        env:
          EVENT: ${{ github.event_name }}
          PAX_CI_REF: ${{ github.ref }}
          PAX_LARGE_RUNNER: ${{ vars.PAX_LARGE_RUNNER }}
        run: tools/ci-plan --github-output "$GITHUB_OUTPUT"
'''
    for job in HEAVY:
        wired += (f'  {job}:\n    needs: [plan, runner-packages]\n'
                  f"    if: contains(fromJSON(needs.plan.outputs.suites), '{job}')\n"
                  f'    runs-on: {FROM_PLAN}\n    steps:\n      - uses: actions/checkout@v4\n{IMAGE_STEP}\n')
    cases.append(('route-bypasses', all(ok for ok, _ in check_jobs(wired) + check_route(wired)) and
                  all(any(not ok for ok, _ in check_jobs(odd) + check_route(odd)) for odd in (
                      wired.replace('          PAX_CI_REF: ${{ github.ref }}\n', ''),
                      wired.replace('heavy_runner: ${{ steps.plan.outputs.heavy_runner }}', 'heavy_runner: pax-runner'),
                      wired.replace('    runs-on: ' + FROM_PLAN, '    runs-on: pax-runner'),
                      wired.replace('    runs-on: ' + FROM_PLAN, '    runs-on: [self-hosted, Linux]'),
                      wired.replace('    runs-on: ' + FROM_PLAN, '    runs-on: ubuntu-24.04'),
                      wired.replace(IMAGE_STEP, IMAGE_STEP.replace('        env:', '        if: false\n        env:')),
                      wired + '  extra:\n    runs-on: ' + FROM_PLAN + '\n',
                  )), 'refuses missing trust input, forced label, bypasses, and extra consumers'))
    pooled = wired.replace(
        '      heavy_runner: ${{ steps.plan.outputs.heavy_runner }}\n',
        '      heavy_runner: ${{ steps.plan.outputs.heavy_runner }}\n'
        '      pool_runner: ${{ steps.plan.outputs.pool_runner }}\n      pool_suites: ${{ steps.plan.outputs.pool_suites }}\n'
    ).replace(
        '          PAX_LARGE_RUNNER: ${{ vars.PAX_LARGE_RUNNER }}\n',
        '          PAX_LARGE_RUNNER: ${{ vars.PAX_LARGE_RUNNER }}\n'
        '          PAX_POOL_RUNNERS: ${{ vars.PAX_POOL_RUNNERS }}\n          PAX_POOL_SUITES: ${{ vars.PAX_POOL_SUITES }}\n'
        '          PAX_REPOSITORY: ${{ github.repository }}\n'
        '          PAX_HEAD_REPOSITORY: ${{ github.event.pull_request.head.repo.full_name }}\n')
    for job in POOL:
        pooled += f'  {job}:\n    needs: [plan, runner-packages]\n    runs-on: {from_pool(job)}\n    steps:\n      - run: true\n'
    head = '          PAX_HEAD_REPOSITORY: ${{ github.event.pull_request.head.repo.full_name }}\n'
    one = '    runs-on: ' + from_pool('mpx4-tcp')
    odds = (pooled.replace(head, ''), pooled.replace(head, head.replace('github.event.pull_request.head.repo.full_name', 'github.repository')),
            pooled.replace('pool_runner: ${{ steps.plan.outputs.pool_runner }}', 'pool_runner: \'["self-hosted","pax-pool"]\''),
            pooled.replace(one, '    runs-on: [self-hosted, pax-pool]'),
            pooled.replace(one, '    runs-on: ' + from_pool('mpx5-users')),
            pooled.replace(one, '    runs-on: ${{ fromJSON(needs.plan.outputs.pool_runner) }}'),
            pooled.replace(one, '    runs-on: ubuntu-24.04'),
            pooled + '  extra:\n    runs-on: ' + from_pool('extra') + '\n',
            pooled + '  extra:\n    runs-on: ubuntu-24.04\n    env:\n      SWITCH: ${{ vars.PAX_POOL_RUNNERS }}\n')
    cases.append(('pool-bypasses', all(ok for ok, _ in check_jobs(pooled) + check_route(pooled) + check_pool(pooled))
                  and all(odd != pooled and any(not ok for ok, _ in check_jobs(odd) + check_pool(odd)) for odd in odds),
                  'refuses a lost or false head repository, a forced label, another job\'s name, and extra consumers'))
    for name, image_os, ok in [('os-release-24.04', 'ubuntu24', True), ('os-release-24.04', None, True),
                               ('os-release-24.04', 'ubuntu26', False), ('os-release-26.04', 'ubuntu26', False),
                               ('os-release-26.04', None, False), ('no-such-file', None, False)]:
        verdict = check_image(LINUX, d / name, image_os, None)
        cases.append(('image %s ImageOS=%s' % (name, image_os or 'unset'), verdict[0] == ok, verdict[1]))
    paid = 'pax-runner'
    paid_image = (paid in IMAGES and
                  check_image(paid, d / 'os-release-24.04', 'ubuntu24', None)[0] and
                  not check_image(paid, d / 'os-release-26.04', 'ubuntu26', None)[0])
    print('%s runner/paid-image larger runner uses Ubuntu 24.04, not 26.04' % ('PASS' if paid_image else 'FAIL'))
    failed = not paid_image
    for name, ok, detail in cases:
        print('%s runner/selftest %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else ': ' + detail))
        failed |= not ok
    return failed


def current_image(label):
    return check_image(label, '/etc/os-release', os.environ.get('ImageOS'),
                       os.environ.get('ImageVersion'))


def main(argv):
    if argv == ['--selftest']:
        return 1 if selftest() else 0
    if argv[:1] == ['--image']:
        if len(argv) != 2 or argv[1] not in IMAGES:
            print('ci-runners: --image needs a known Linux runner label', file=sys.stderr)
            return 2
        ok, line = current_image(argv[1])
        print(line)
        return 0 if ok else 1
    runner = '--runner' in argv
    rest = [a for a in argv if a != '--runner']
    workflow = Path(rest[0]) if rest else WORKFLOWS / 'ci.yml'
    text = workflow.read_text()
    rows = check_jobs(text) + check_route(text) + check_pool(text)
    if not rest:
        rows.append(check_workflows(p.name for p in WORKFLOWS.iterdir()))
    if runner:
        rows.append(current_image(LINUX))
    for _, line in rows:
        print(line)
    bad = sum(not ok for ok, _ in rows)
    print('ci-runners: %d of %d rows FAIL' % (bad, len(rows)) if bad else
          'ci-runners: every row of %d PASS' % len(rows))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
