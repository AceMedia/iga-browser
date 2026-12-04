import unittest
from pathlib import Path


class AppIconTests(unittest.TestCase):
    def test_accent_recolours_only_rose_pixels(self):
        try:
            from PyQt6.QtGui import QImage
        except ModuleNotFoundError:
            self.skipTest("PyQt6 unavailable")
        from iga_browser.pixelicon import tint_app_image
        original = QImage(str(Path(__file__).resolve().parents[1] / "iga_browser/art/iga-icon.png"))
        changed = tint_app_image(original, "#ffc37b")
        old = {(original.pixelColor(x,y).getRgb()) for x in range(original.width()) for y in range(original.height())}
        new = {(changed.pixelColor(x,y).getRgb()) for x in range(changed.width()) for y in range(changed.height())}
        self.assertEqual(old - {(255,121,158,255)}, new - {(255,195,123,255)})
        self.assertIn((255,195,123,255), new)
        self.assertIn((88,169,197,255), new)
        self.assertIn((0,0,0,0), new)

if __name__ == "__main__": unittest.main()
