#!/usr/bin/env python3
"""The gate observer must not turn a late or skipped rescue into success."""
from pathlib import Path
import runpy
import unittest


class Gate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = staticmethod(runpy.run_path(str(Path(__file__).with_name('gate.py')))['judge'])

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
              'Maintenance: init, install, upgrade, remove, status, verify, rescue, exit. Root is /.\n'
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


if __name__ == '__main__':
    unittest.main()
