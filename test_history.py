import csv
import unittest

from history import export_csv


class History(unittest.TestCase):
    def test_empty_export_has_headers(self):
        data = export_csv([]).decode().splitlines()
        self.assertEqual(len(data), 1)
        self.assertIn('queue_seconds', data[0])

    def test_export_preserves_values_and_escapes_model_name(self):
        data = export_csv([(0, '=test,model', 'Chat', 5, 2.5, 2, 0)])
        _, row = csv.reader(data.decode().splitlines())
        self.assertEqual(row, ['1970-01-01T00:00:00+00:00', "'=test,model",
                               'Chat', '5', '2.5', '2', '0'])
