#!/usr/bin/env python3
"""The gate observer must not turn a late or skipped rescue into success."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


class Gate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gate = runpy.run_path(str(Path(__file__).with_name('gate.py')))
        cls.check = staticmethod(gate['judge'])
        cls.end = staticmethod(gate['judge_end'])
        cls.ends = gate['ENDS']
        cls.notice = staticmethod(gate['judge_notice'])
        cls.gate = gate

    def test_order(self):
        ok = 'PROBE rescue\ninit: package recovery complete\nPROBE service clean\npax login: '
        self.check('order', ok)
        with self.assertRaises(ValueError):
            self.check('order', 'PROBE service clean\nPROBE rescue\ninit: package recovery complete\npax login: ')

    def test_missing_or_duplicate(self):
        ok = 'PROBE rescue\ninit: package recovery complete\nPROBE service clean\npax login: '
        for bad in [ok.replace('PROBE rescue', 'echo PROBE rescue'), 'PROBE rescue\n' + ok,
                    ok.replace('clean', 'dirty'), ok.replace('login: ', ''), 'PANIC failure\n' + ok]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check('order', bad)

    def test_console_is_live(self):
        ok = 'PROBE refuse\nPackage rescue> status\nRecovery blocked: rescue exited 9\nPackage rescue> '
        self.check('refusal', ok)
        for bad in (ok.split('status')[0], ok + 'pax login: ', ok + 'PROBE service clean\n',
                    ok + 'Package maintenance> ', ok.replace('exited 9', 'exited 0')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check('refusal', bad)

    def test_refusal_cannot_be_cleared_by_a_late_hook(self):
        ok = 'PROBE refuse\nPackage rescue> status\nRecovery blocked: rescue exited 9\nPackage rescue> '
        for bad in [ok + 'PROBE rescue\n', ok + 'init: package recovery complete\n']:
            with self.assertRaises(ValueError):
                self.check('refusal', bad)

    def test_status_not_an_echo(self):
        with self.assertRaises(ValueError):
            self.check('handoff', 'Package rescue> echo Recovery blocked: init unavailable\nPackage rescue> ')

    def test_retry_does_not_continue_after_a_refusal(self):
        one = 'PROBE refuse\nPackage rescue> '
        self.check('retry', one + 'retry\n' + one)
        for bad in (one, one + one + 'pax login: ', one + one + 'Package maintenance> '):
            with self.assertRaises(ValueError):
                self.check('retry', bad)

    def test_late_input_and_unrestored_echo(self):
        sample = ('Maintenance root password: \ninit: maintenance authentication refused\n'
                  'Package rescue> status\nRecovery blocked: maintenance authentication refused\nPackage rescue> ')
        for key in ('unconfigured', 'interrupt', 'eof'):
            self.check(key, sample)
            for bad in (sample.replace('> status', '> '), sample.replace('> status', '> not-the-test-password\nPackage rescue> status')):
                with self.assertRaises(ValueError):
                    self.check(key, bad)

    def test_ordinary_wrong_answer_must_not_echo(self):
        ok = 'PROBE service clean\npax login: root\nPassword: \nLogin incorrect\npax login: '
        self.check('ordinary', ok)
        with self.assertRaises(ValueError):
            self.check('ordinary', ok.replace('Password: ', 'Password: not-the-test-password'))

    def test_authenticated_only(self):
        ok = ('Maintenance root password: \ninit: maintenance authentication refused\n'
              'Package rescue> retry\nMaintenance root password: \n'
              'Maintenance: init, install, upgrade, remove, status, verify, rescue, exit, restart, poweroff. Root is /.\n'
              'Package maintenance> autoremove\n'
              'Unknown maintenance command\nPackage maintenance> upgrade molt\nPROBE upgrade molt\npxg exit 0\n'
              'Package maintenance> status --root /elsewhere\n'
              'Maintenance always uses --root /\nPackage maintenance> status\n'
              'PROBE maintenance\npxg exit 0\nPackage maintenance> exit\ninit: maintenance closed\nPackage rescue> ')
        self.check('auth', ok)
        for bad in ('Package maintenance> ' + ok, ok.replace('PROBE maintenance', ''),
                    ok.replace('> status\n', '> \n'), ok.replace('> retry', '> '),
                    ok + 'pax login: ', ok + 'PROBE service clean\n',
                    ok.replace('PROBE upgrade molt\npxg exit 0\n', 'Unknown maintenance command\n'),
                    ok.replace('install, upgrade, remove', 'install, remove')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.check('auth', bad)

    def test_ends(self):
        self.assertEqual(len(self.ends), 13)
        for case in self.ends:
            word, prompt, *state = case.split('-')
            at = 'Package maintenance> ' if prompt == 'maintenance' else 'Package rescue> '
            first = ('Maintenance: init, install, upgrade, remove, status, verify, rescue, exit, restart, poweroff. '
                     'Root is /.\n' if prompt == 'maintenance' else
                     'Package rescue: status, help, retry, restart, poweroff. For offline repair, boot rescue media.\n')
            again = ' Package recovery runs again at the next start.'
            said = {'restart': 'Restarting.', 'poweroff': 'Powering off.'}[word] + ('' if state == ['none'] else again)
            program = {'restart': 'reboot', 'poweroff': 'poweroff'}[word]
            who = program if prompt == 'handoff' else 'init'
            how = 'restarting' if word == 'restart' else 'halting'
            stays = state in (['missing'], ['unsafe'])
            last = (f'Cannot {word}: /bin/{program} is missing or unsafe\nPackage rescue> ' if stays else
                    f'PAX: the end\nuser: {who} pid 1 reboot(2): the volumes written and marked clean; {how}\n')
            ok = f'{first}{at}{word} now\n{word} takes no argument\n{at}{word}\n{said}\n{last}'
            with self.subTest(case=case):
                self.end(case, ok)
            wrong = [ok.replace(said + '\n', said + ' Done.\n'), ok.replace(f'{word} takes no argument\n', ''),
                     ok.replace(', restart, poweroff', ''), ok + 'pax login: ', 'PROBE service clean\n' + ok,
                     ok + 'PANIC\n', ok.replace(f'{at}{word}\n', ''),
                     ok.replace(said, said + again) if state == ['none'] else ok.replace(again, '')]
            if stays:
                wrong += [ok.replace('unsafe\nPackage rescue> ', 'unsafe\n'), ok.replace('/bin/' + program, '/bin/pxg')]
            else:
                wrong += [ok.replace(how, 'resting'), ok.replace('marked clean;', 'marked clean (an I/O error: 5);'),
                          ok.replace('user: ', 'user: x'), ok.replace('user: ', 'user- '), ok + at]
            for n, bad in enumerate(wrong):
                with self.subTest(case=case, bad=n), self.assertRaises(ValueError):
                    self.end(case, bad)


    def test_notices(self):
        g = self.gate
        for case, (code, said, line) in g['NOTICES'].items():
            said = said.decode('latin-1')
            shown = f"PAX: {line}\n{g['DO']}\n"
            if line is None:
                ok = f'{said}\nPROBE rescue\nPackage rescue> status\nRecovery blocked: rescue exited {code}\nPackage rescue> '
                wrong = [ok + 'pax login: ', ok + 'PROBE service clean\n', ok + shown, ok.replace(f'exited {code}', 'exited 99')]
            else:
                begin = f'{said}\nPROBE rescue\ninit: package recovery complete\nPROBE service clean\npax login: root\nPassword: \n'
                cut = 'login: failed to execute /bin/sh: No such file or directory\n'
                end = 'user: reboot pid 9 reboot(2): the volumes written and marked clean; restarting\n' if case == g['AGAIN'] else cut
                ok = begin + shown + end
                self.notice(case, begin + end, again=True)
                wrong = [begin + end, begin + end + shown, shown + begin + end, begin + shown + shown + end,
                         ok.replace(g['DO'] + '\n', ''), ok.replace(f'PAX: {line}', f'PAX: {line}y'), ok + 'Package rescue> ',
                         ok.replace('service clean', 'service dirty')]
                if case == g['AGAIN']:  # A start that was cut says nothing about the next one.
                    wrong.append(begin + shown + cut)
                if case in ('notice-10', 'notice-0'):
                    wrong.append(ok.replace('warning: something else\n', '', 1))
                if case == 'notice-10-control':
                    wrong.append(ok.replace('io-read?', 'io-read\x1b[0m?'))
                with self.subTest(case=case), self.assertRaises(ValueError):
                    self.notice(case, ok, again=True)
            with self.subTest(case=case):
                self.notice(case, ok)
            for n, bad in enumerate(wrong):
                with self.subTest(case=case, bad=n), self.assertRaises(ValueError):
                    self.notice(case, bad)

    def test_late(self):
        g = self.gate
        self.assertGreater(g['FLOODS'] * (len(g['FLOOD']) + 1), 2 * 65536)
        for case, (code, said, line) in g['LATES'].items():
            blocked = 'Recovery blocked: rescue timed out; reboot required\n'
            lost = f"PAX: {line}\n{g['DO']}\ninit: this notice came after the time limit; no login will show it\n" if line else ''
            ended = f'\ninit: rescue exited {code} after the time limit; reboot required\n'
            ok = (f'\n{blocked}Package rescue> status\n{blocked}Package rescue> {said.decode()}PROBE rescue\n{ended}{lost}'
                  f'Package rescue> status\n{blocked}Package rescue> restart\nRestarting.\n')
            with self.subTest(case=case):
                g['judge_late'](case, ok)
            wrong = [ok.replace(g['LAST'] + '\n', ''), ok.replace(g['FLOOD'] + '\n', '', 1), ok.replace('PROBE rescue\n', ''),
                     ok.replace(ended, ''), ok.replace(f'exited {code}', 'exited 7'), ok + 'pax login: ',
                     ok.replace('> status', '> '), ok + 'PROBE service clean\n',
                     ok.replace(lost, '') if line else ok + g['DO']]
            for n, bad in enumerate(wrong):
                with self.subTest(case=case, bad=n), self.assertRaises(ValueError):
                    g['judge_late'](case, bad)

    def test_shell_shows_the_notice_once_over_ssh(self):
        """/etc/shrc on a terminal over ssh: the shell that leads the session, and no other; login shows it on the console."""
        text = (Path(__file__).resolve().parents[2] / 'user/shrc').read_text()
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'shrc').write_text(text.replace('/run/pax-notice', f'{d}/notice').replace('/proc/$$/stat', f'{d}/stat'))

            def shell(leads, tty):
                stat = f'printf "%s (sh) S 1 1 %s 0\\n" $$ {"$$" if leads else 1} > {d}/stat; . {d}/shrc'
                env = {'PATH': '/usr/bin:/bin', **({'SSH_TTY': tty} if tty else {})}
                return subprocess.run(['/bin/sh', '-c', stat], env=env, capture_output=True, text=True, timeout=20).stdout
            self.assertEqual(shell(True, '/dev/pts/0'), '')
            (d / 'notice').write_text('PAX: one %s \\n line\nWhat to do: that\n')
            self.assertEqual(shell(True, '/dev/pts/0'), 'PAX: one %s \\n line\nWhat to do: that\n')
            self.assertEqual(shell(False, '/dev/pts/0'), '')
            self.assertEqual(shell(True, ''), '')


if __name__ == '__main__':
    unittest.main()
