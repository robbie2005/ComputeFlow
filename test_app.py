import unittest
from app import choose, models, warm_model
from unittest.mock import patch


class Scheduling(unittest.TestCase):
    queue = [dict(model='a', at=0), dict(model='b', at=3), dict(model='b', at=4)]

    def test_reuse(self):
        self.assertEqual(choose(self.queue, 'b', 6), 1)

    def test_evicted_model_loses_priority(self):
        self.assertEqual(choose(self.queue, warm_model('b', set()), 6), 0)
        self.assertEqual(choose(self.queue, warm_model('b', {'b'}), 6), 1)

    def test_aging(self):
        self.assertEqual(choose(self.queue, 'b', 15), 0)

    def test_no_warm_model(self):
        self.assertEqual(choose(self.queue, None, 7), 0)

    @patch('app.api')
    def test_filter(self, request):
        request.return_value = dict(models=[dict(name='local', size=1),
                                          dict(name='remote', size=1, remote_host='example')])
        self.assertEqual(models(), {'local': 1})
