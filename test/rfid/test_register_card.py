""" Tests for registering cards through ``cards.register_card``
"""
import sys
import unittest
from unittest.mock import MagicMock

# zmq is hard to install for CI (see issue #2050): mock the publisher
sys.modules['jukebox.publishing'] = MagicMock()

import jukebox.plugs as plugs  # noqa: E402

# Do not try to register the plugin on import
plugs.register = lambda f: f
plugs.finalize = lambda f: f
plugs.atexit = lambda f: f

import components.rfid.cards as cards  # noqa: E402


class FakeCards(dict):
    """Card database double: a dict that can be used as a context manager and saved"""
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def save(self, *args, **kwargs):
        pass


class TestRegisterCard(unittest.TestCase):
    def setUp(self):
        self._orig = cards.cfg_cards
        cards.cfg_cards = FakeCards()
        cards.cmd_alias_definitions = {'inc_volume': {}}
        plugs.loaded_as = lambda name: 'cards'

    def tearDown(self):
        cards.cfg_cards = self._orig

    def test_args_and_kwargs_are_stored_separately(self):
        cards.register_card('0009', 'inc_volume', args=[15], kwargs={'step': 2})
        self.assertEqual(cards.cfg_cards['0009']['args'], [15])
        self.assertEqual(cards.cfg_cards['0009']['kwargs'], {'step': 2})

    def test_kwargs_without_args(self):
        cards.register_card('0009', 'inc_volume', kwargs={'step': 2})
        self.assertNotIn('args', cards.cfg_cards['0009'])
        self.assertEqual(cards.cfg_cards['0009']['kwargs'], {'step': 2})

    def test_unknown_alias_is_refused(self):
        with self.assertRaises(KeyError):
            cards.register_card('0009', 'nope')
