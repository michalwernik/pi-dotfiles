import itertools
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent / 'skills/research-hub'))
import hub


class Routing(unittest.TestCase):
    def test_all_subsets(self):
        for size in range(1, 5):
            for names in itertools.combinations(['github', 'web', 'reddit', 'discord'], size):
                with self.subTest(names=names), patch.object(hub, 'github') as git:
                    result = hub.research(','.join(names), 'topic')
                    self.assertEqual(list(result), list(names))
                    self.assertEqual(git.call_count, int('github' in names))

    def test_sites(self):
        result = hub.research('reddit, discord,reddit,web', 'topic')
        self.assertEqual(result['reddit']['args']['site'], 'reddit.com')
        self.assertEqual(result['discord']['args']['site'], 'answeroverflow.com')
        self.assertNotIn('site', result['web']['args'])

    def test_invalid_fails_before_network(self):
        with patch.object(hub, 'urlopen') as request:
            with self.assertRaises(ValueError):
                hub.research('github,tiktok', 'topic')
            request.assert_not_called()

    def test_network_failure_keeps_other_tasks(self):
        with patch.object(hub, 'urlopen', side_effect=TimeoutError()):
            result = hub.research('github,reddit', 'topic')
            self.assertIn('error', result['github'])
            self.assertEqual(result['reddit']['tool'], 'web_search')
