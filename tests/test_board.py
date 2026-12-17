import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["GAME_STUDIO_TEST_HARNESS"] = "none"  # a person at a terminal, whatever runs the tests

ROOT = Path(__file__).resolve().parents[1]
try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipUnless(Image, "needs Pillow")
class BoardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, colour in (("a", (255, 0, 0)), ("b", (0, 255, 0)), ("c", (0, 0, 255))):
            im = Image.new("RGB", (1280, 720), (0, 0, 0))
            for x in range(600, 700, 2):  # one-pixel stripes: any scaling turns them grey
                for y in range(300, 400):
                    im.putpixel((x, y), colour)
            im.save(self.dir / (name + ".png"))

    def board(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "board.py"), str(self.dir / "out.png"), *args],
                              capture_output=True, text=True, cwd=self.dir)

    def test_tiles_keep_every_pixel_and_no_sheet_outgrows_the_limit(self):
        r = self.board("--box", "500,250,1300,450", "--max", "1000", "a=a.png", "b=b.png", "c=c.png")
        self.assertEqual(r.returncode, 0, r.stderr)
        first = Image.open(self.dir / "out.png")
        self.assertEqual(first.size, (800, 642))  # 800 wide tiles stack, three rows of 200 + label
        self.assertEqual([first.getpixel((x, 14 + 100)) for x in (100, 101, 102)], [(255, 0, 0), (0, 0, 0), (255, 0, 0)])
        r = self.board("--box", "500,250,1300,450", "--max", "500", "a=a.png")
        self.assertIn("crop it with --box", r.stderr)
        r = self.board("--box", "600,300,1000,700", "--max", "820", "a=a.png", "b=b.png", "c=c.png")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Image.open(self.dir / "out.png").size, (800, 414))  # two tiles fill a row; a second row would pass the limit
        self.assertEqual(Image.open(self.dir / "out_2.png").size, (400, 414))


if __name__ == "__main__":
    unittest.main()
