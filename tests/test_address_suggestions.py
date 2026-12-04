import unittest

from iga_browser.browser import GOOGLE, history_suggestions, search_template, settings_from, to_url


class AddressSuggestionsTests(unittest.TestCase):
    def test_google_default_and_explicit_search_choice(self):
        self.assertEqual(search_template(settings_from({})['iga_search']), GOOGLE)
        self.assertEqual(to_url('two words', GOOGLE), ('search', 'https://www.google.com/search?q=two+words'))
        self.assertEqual(to_url('example.com', GOOGLE), ('url', 'https://example.com'))
        self.assertIsNone(search_template(settings_from({'iga_search': 'none'})['iga_search']))

    def test_suggestion_popup_navigation_and_private_exclusion(self):
        import importlib.util, os, subprocess, sys
        from pathlib import Path
        if importlib.util.find_spec('PyQt6') is None:
            self.skipTest('PyQt6 unavailable')
        env = os.environ.copy()
        if sys.platform.startswith('linux'):
            env['QTWEBENGINE_DISABLE_SANDBOX'] = '1'
        fixture = Path(__file__).parent / 'fixtures' / 'address_suggestions.py'
        for arguments in ([], ['--keyboard']):
            with self.subTest(keyboard=bool(arguments)):
                run = subprocess.run([sys.executable, str(fixture), *arguments], env=env, capture_output=True, text=True, timeout=45)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertIn('PASS suggestions', run.stdout)

    def test_local_history_matches_titles_and_search_terms_and_deduplicates(self):
        visits = [
            {'url': 'https://www.google.com/search?q=cats+and+dogs', 'title': 'Google Search'},
            {'url': 'https://www.google.com/search?q=cats+and+dogs', 'title': 'Google Search'},
            {'url': 'https://example.com/pets', 'title': 'Cats at home'},
            {'url': 'https://[', 'title': 'corrupt'},
            {'url': 'file:///private', 'title': 'cats'},
        ]
        self.assertEqual(history_suggestions('CATS', visits), ['cats and dogs', 'https://example.com/pets'])
        self.assertEqual(history_suggestions('', visits), [])
        self.assertEqual(history_suggestions('cats', visits, 1), ['cats and dogs'])


if __name__ == '__main__':
    unittest.main()
