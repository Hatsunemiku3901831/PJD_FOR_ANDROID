import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from pjd.movie_motion import difference, main


class MovieMotionTests(unittest.TestCase):
    def test_all_adjacent_pixel_differences(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = []
            for number, level in enumerate((0, 20, 80)):
                path = Path(temp) / f"{number}.png"
                Image.new("L", (128, 72), level).save(path)
                paths.append(path)
            self.assertEqual(difference(paths), 40)
            self.assertEqual(difference([paths[0], paths[0]]), 0)

    def test_requires_a_pair(self):
        with self.assertRaises(ValueError):
            difference([])

    def test_fixed_motion_threshold(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = [Path(temp) / f"{i}.png" for i in range(3)]
            for levels, expected in [((0, 0, 0), "不动"), ((0, 13, 27), "不动"),
                                     ((0, 14, 28), "动"), ((0, 27, 54), "动")]:
                with self.subTest(levels=levels):
                    for path, level in zip(paths, levels):
                        Image.new("L", (64, 36), level).save(path)
                    output = io.StringIO()
                    with patch("sys.argv", ["movie_motion", *map(str, paths)]), redirect_stdout(output):
                        main()
                    self.assertEqual(output.getvalue().splitlines()[-1], expected)


if __name__ == "__main__":
    unittest.main()
