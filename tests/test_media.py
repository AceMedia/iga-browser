import unittest
from iga_browser.media import clean_bands, clean_snapshot

class MediaDataTests(unittest.TestCase):
    def test_bounds_and_sanitises_page_metadata(self):
        value={'playback':'playing','title':' Song  title ', 'artist':'A'*400,'album':'Example',
               'canControl':True,'artwork':[{'src':'javascript:alert(1)'},{'src':'https://user:pass@example.test/a'},
                                             {'src':'https://example.test/art.png'}]}
        result=clean_snapshot(value)
        self.assertEqual(result['title'],'Song title')
        self.assertEqual(len(result['artist']),256)
        self.assertEqual(result['artwork'],['https://example.test/art.png'])
        self.assertTrue(result['can_control'])
        self.assertIsNone(clean_snapshot({'playback':'none'}))
    def test_only_eight_bounded_frequency_bands_are_accepted(self):
        self.assertEqual(clean_bands({'status':'active','bands':[0,1,2,3,4,5,6,255]}),(0,1,2,3,4,5,6,255))
        for bands in ([1]*7,[1]*7+[256],[1]*7+[True]):
            self.assertEqual(clean_bands({'status':'active','bands':bands}),())
        self.assertEqual(clean_bands({'status':'unavailable','bands':[0]*8}),())

if __name__ == '__main__': unittest.main()
