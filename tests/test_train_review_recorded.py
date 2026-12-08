"""A train review's session is recorded on its train, never on the train's newest step post (2026-11-30: three train
reviews were recorded on q-cl77, cl79 and cl92). Break: print `pid` again in the web start line and
test_printed_line_names_the_train fails."""
import glob
import importlib.util
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = "\n".join(open(p, encoding="utf-8").read() for p in [os.path.join(ROOT, "scripts", "kit.py")] + sorted(
    glob.glob(os.path.join(ROOT, "kit", "kitcore", "kitpy_*.py"))))     # P3.4: kit.py and its pieces


class TrainReviewRecorded(unittest.TestCase):
    def test_printed_line_names_the_train(self):
        i = SRC.find("NOT STARTED by the kit (a web session cannot start one)")
        block = SRC[i:i + 700]
        self.assertIn('("--train %s" % train) if train else pid', block)

    def test_session_id_with_train_goes_on_the_train_post(self):
        i = SRC.find('if a.session_id and (a.post or a.train):')
        self.assertGreater(i, 0)
        self.assertIn('"_train-" + a.train', SRC[i:i + 600])


if __name__ == "__main__":
    unittest.main()
