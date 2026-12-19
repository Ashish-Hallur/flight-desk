"""Run from anywhere with Python 3.11+ or the isolated embedded distribution."""
from pathlib import Path
import sys
import unittest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
suite = unittest.defaultTestLoader.discover(str(root/'tests'))
sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
