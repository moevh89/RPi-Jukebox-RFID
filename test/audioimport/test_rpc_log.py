""" The RPC server must not write whole upload pieces into the log
"""
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.modules['jukebox.publishing'] = MagicMock()

with patch.dict(sys.modules, {'zmq': MagicMock()}):
    from jukebox.rpc.server import _shorten


class TestShorten(unittest.TestCase):
    def test_short_request_unchanged(self):
        request = {'package': 'player', 'plugin': 'ctrl', 'method': 'play'}
        self.assertEqual(_shorten(request), str(request))

    def test_large_request_is_cut(self):
        request = {'kwargs': {'data': 'A' * 400000}}
        text = _shorten(request)
        self.assertLess(len(text), 400)
        self.assertIn('characters)', text)


if __name__ == '__main__':
    unittest.main()
