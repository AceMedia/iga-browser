import unittest
from iga_browser.tab_groups import TabStrip

class Groups(unittest.TestCase):
    def test_group_members_stay_together_and_preserve_objects(self):
        strip = TabStrip()
        a, b, c, d = (object() for _ in range(4))
        for tab in (a, b, c, d): strip.add(tab)
        group = strip.create_group(b, 'Music', '#ff00ff')
        self.assertEqual(strip.tabs, [a, b, c, d])
        strip.assign(d, group)
        self.assertEqual(strip.tabs, [a, b, d, c])
        strip.ungroup(b)
        self.assertEqual(strip.tabs, [a, d, b, c])
        self.assertNotIn(b, strip.membership)
        strip.move_group(group, 0)
        self.assertEqual(strip.tabs, [d, a, b, c])

    def test_removing_the_last_group_keeps_tab_in_position(self):
        strip = TabStrip()
        a, b, c = (object() for _ in range(3))
        for tab in (a, b, c): strip.add(tab)
        group = strip.create_group(b, 'Music', 'pink')
        strip.ungroup(b)
        self.assertEqual(strip.tabs, [a, b, c])
        self.assertNotIn(group, strip.groups)

    def test_transfer_keeps_live_references_and_is_atomic(self):
        source, target = TabStrip(), TabStrip()
        a, b, c = (object() for _ in range(3))
        source.add(a); source.add(b); target.add(c)
        group = source.create_group(a, 'Work', 'blue')
        source.assign(b, group)
        source.transfer_group(group, target, 0)
        self.assertEqual(source.tabs, [])
        self.assertEqual(target.tabs, [a, b, c])
        self.assertIs(target.tabs[0], a)
        self.assertEqual(target.membership[b], group)
        with self.assertRaises(ValueError): target.transfer_tab(a, source, 0, 'missing')
        self.assertEqual(target.tabs, [a, b, c])
        target.transfer_tab(a, source, 0)
        self.assertIs(source.tabs[0], a)
        self.assertNotIn(a, target.membership)
        self.assertEqual(target.groups[group].name, 'Work')

    def test_group_invariants_and_invalid_transfer(self):
        strip, target = TabStrip(), TabStrip()
        a, b, c, d = (object() for _ in range(4))
        for tab in (a, b, c): strip.add(tab)
        group = strip.create_group(a, 'Work', 'pink')
        strip.assign(b, group)
        strip.add(d, 1)
        self.assertEqual(strip.tabs, [a, b, d, c])
        strip.rename_group(group, 'Research', 'blue')
        self.assertEqual(strip.groups[group].name, 'Research')
        target.add(a)
        with self.assertRaises(ValueError): strip.transfer_group(group, target, 0)
        self.assertEqual(strip.tabs, [a, b, d, c])
        self.assertEqual(target.tabs, [a])
        strip.dissolve_group(group)
        self.assertEqual(strip.tabs, [a, b, d, c])
        self.assertEqual(strip.membership, {})

if __name__ == '__main__': unittest.main()
