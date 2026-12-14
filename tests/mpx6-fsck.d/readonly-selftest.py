#!/usr/bin/env python3
"""Prove report-only fixture accounting rejects missing/duplicate subcases."""
from pathlib import Path
import runpy
import unittest

API = runpy.run_path(str(Path(__file__).with_name('readonly.py')), run_name='readonly_test_api')


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.cases = [dict(row=row, name=name) for row, names in API['EXPECTED'].items()
                      for name in sorted(names)]
        self.results = [dict(name=c['name']) for c in self.cases]

    def test_complete(self):
        self.assertTrue(API['manifest_ok'](self.cases, self.results, self.cases))

    def test_missing_fixture(self):
        cases = self.cases[1:]
        self.assertFalse(API['manifest_ok'](cases, self.results[1:], cases))

    def test_missing_result(self):
        self.assertFalse(API['manifest_ok'](self.cases, self.results[1:], self.cases))

    def test_duplicate_result(self):
        self.assertFalse(API['manifest_ok'](self.cases, self.results[1:] + self.results[1:2], self.cases))

    def test_extra_fixture(self):
        self.assertFalse(API['manifest_ok'](self.cases + self.cases[:1], self.results, self.cases))

    def test_selected_row(self):
        cases = [c for c in self.cases if c['row'] == 'FR-duplicate-name']
        self.assertTrue(API['manifest_ok'](self.cases, [dict(name=c['name']) for c in cases], cases))


if __name__ == '__main__':
    unittest.main()
