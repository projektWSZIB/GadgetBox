"""GB-14 / QA 1, 4. Zachowujemy oryginalny zapis w staging."""
from unittest import TestCase

from etl.config.contracts import CONTRACTS
from etl.validation.technical import valid, validate


class TypedKeys(TestCase):
    def setUp(self):
        self.spec = CONTRACTS['shop/order_lines.csv']
        self.row = ['A', '1', 'OF-A', '1', '50.00', '10.00', '', '', '', '2026-10-15T10:00:00+02:00']

    def lines(self, *rows):
        return validate(self.spec, self.spec.headers, rows)

    def test_all_conflicting_typed_keys(self):
        bad = self.row.copy()
        bad[1], bad[3] = '01', '2'
        out = self.lines(self.row, bad, self.row)
        self.assertEqual(out.accepted, [])
        self.assertEqual([(r.code, r.key) for r in out.rejected],
                         [('T-04', 'A|1'), ('T-04', 'A|01'), ('T-04', 'A|1')])

    def test_int_spelling_and_rz08_keep_raw(self):
        alt = self.row.copy()
        alt[1] = '01'
        out = self.lines(self.row, alt, alt)
        self.assertEqual([r[1] for _, r in out.accepted], ['1', '01', '01'])

    def test_width_conflict(self):
        for bad in (self.row[:-1], self.row + [''], self.row[:2]):
            self.assertEqual([r.code for r in self.lines(bad, self.row).rejected], ['T-04'] * 2)
        out = self.lines(self.row[:1], self.row)
        self.assertEqual([r.code for r in out.rejected], ['T-02'])
        self.assertEqual(len(out.accepted), 1)

    def test_timestamp_equivalence_and_preservation(self):
        spec = CONTRACTS['shop/order_status_history.csv']
        a = ['A', 'paid', '2026-10-15T00:01:00+02:00']
        b = ['A', 'paid', '2026-10-14T22:01:00.000000+00:00']
        out = validate(spec, spec.headers, [a, b])
        self.assertEqual(out.accepted, [(1, tuple(a)), (2, tuple(b))])
        self.assertEqual([r.code for r in validate(spec, spec.headers, [a, b + ['extra']]).rejected],
                         ['T-04', 'T-04'])

    def test_date_key(self):
        spec = CONTRACTS['shop/prices.csv']
        rows = [['A', day, cost] for day, cost in [('2026-01-01', '1.00'),
                ('2026-01-01', '2.00'), ('2026-01-02', '2.00')]]
        out = validate(spec, spec.headers, rows)
        self.assertEqual([r.code for r in out.rejected], ['T-04', 'T-04'])
        self.assertEqual(out.accepted, [(3, tuple(rows[2]))])

    def test_time_bounds(self):
        for offset in ['+02:99', '+02:60', '-00:60', '+16:00', '-16:00', '+24:00']:
            row = self.row[:-1] + ['2026-10-15T10:00:00' + offset]
            self.assertEqual(self.lines(row).rejected[0].code, 'T-02')
        for offset in ['+15:59', '-15:59', '+00:00', '-02:30']:
            self.assertTrue(valid('2026-10-15T10:00:00' + offset, 'time'))

    def test_timezone_same_instant_different_payload(self):
        from dataclasses import replace
        spec = CONTRACTS['shop/order_status_history.csv']
        # Syntetyczny klucz obejmuje czas, a status jest porównywaną treścią.
        spec = replace(spec, keys=('order_number', spec.headers[-1]))
        rows = [['A', 'paid', '2026-10-15T00:01:00+02:00'],
                ['A', 'placed', '2026-10-14T22:01:00+00:00']]
        out = validate(spec, spec.headers, rows)
        self.assertEqual([r.code for r in out.rejected], ['T-04', 'T-04'])
