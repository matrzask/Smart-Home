"""Moduły symulatora importujemy tak samo jak sim.py uruchomiony ze ścieżki simulator/."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "simulator"))
