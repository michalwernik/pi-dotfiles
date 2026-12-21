import unittest
from argparse import Namespace
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch

import ego


class SafetyTests(unittest.TestCase):
    def setUp(self):
        mock = patch.object(ego, 'api')
        self.api = mock.start()
        self.addCleanup(mock.stop)
        self.channels = [dict(id='1', name='src', type=0, parent_id='3'),
                         dict(id='2', name='dst', type=0), dict(id='3', name='cat', type=4)]
        self.a = Namespace(source='1', destination='2', message_id='1' * 18,
                           category_id='3', apply=False, confirm=None)
        self.msg = dict(id=self.a.message_id, channel_id='1', author={'username': 'user'}, content='test')
        self.copy = dict(id='4', channel_id='2', author={'id': 'bot'}, content='test')

    def test_missing_id_never_matches_numeric_name(self):
        with self.assertRaises(SystemExit):
            ego.channel([dict(id='2', name='1' * 18)], '1' * 18)

    def test_no_abbreviated_apply(self):
        with patch('sys.argv', ['ego', 'send', '1', 'text', '--a']), redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit) as ex:
                ego.main()
        self.assertEqual(ex.exception.code, 2)
        self.api.assert_not_called()

    def test_category_requires_exact_plan(self):
        plan = ego.delete_category(self.channels, self.a, '/guilds/5')
        self.a.apply = True
        with self.assertRaises(SystemExit):
            ego.delete_category(self.channels, self.a, '/guilds/5')
        self.a.confirm = plan['confirm']
        self.channels[0]['name'] = 'changed'
        with self.assertRaises(SystemExit):
            ego.delete_category(self.channels, self.a, '/guilds/5')
        self.api.assert_not_called()

    def test_category_stops_if_new_child(self):
        self.a.confirm = ego.delete_category(self.channels, self.a, '/guilds/5')['confirm']
        self.a.apply = True
        self.api.side_effect = [{'id': '1'}, self.channels[1:] + [dict(id='9', type=0, parent_id='3', name='new')]]
        with self.assertRaises(SystemExit):
            ego.delete_category(self.channels, self.a, '/guilds/5')
        self.assertEqual(self.api.call_count, 2)

    def prepare_move(self):
        self.api.return_value = self.msg
        self.a.confirm = ego.move_message(self.channels, self.a)['confirm']
        self.a.apply = True
        self.api.reset_mock()

    def test_changed_text_blocks_copy(self):
        self.prepare_move()
        self.api.return_value = dict(self.msg, content='changed')
        with self.assertRaises(SystemExit):
            ego.move_message(self.channels, self.a)
        self.assertEqual(self.api.call_count, 1)

    def test_bad_copy_or_edited_source_blocks_delete(self):
        self.prepare_move()
        for copy, source in [(dict(self.copy, content='wrong'), self.msg), (self.copy, dict(self.msg, pinned=True))]:
            self.api.side_effect = [self.msg, {'id': 'bot'}, self.copy, copy, source]
            with self.assertRaises(SystemExit):
                ego.move_message(self.channels, self.a)
        self.assertFalse(any('DELETE' in c.args for c in self.api.call_args_list))

    def test_verified_copy_before_delete(self):
        self.prepare_move()
        self.api.side_effect = [self.msg, {'id': 'bot'}, self.copy, self.copy, self.msg, None]
        ego.move_message(self.channels, self.a)
        self.api.assert_called_with('/channels/1/messages/' + self.msg['id'], 'DELETE')
        self.assertEqual(self.api.call_args_list[2].args[2]['allowed_mentions'], {'parse': []})
