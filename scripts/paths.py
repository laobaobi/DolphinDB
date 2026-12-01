"""Locations shared by the offline build scripts."""

import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
EVALUATION = DATA / 'evaluation'
SELECTED = DATA / 'level2_factor_lineage_live_20261201'
CANDIDATES = DATA / 'team_live_5day_20261201'
BUILD = ROOT / 'build'
WORK = BUILD / 'work'
FONT_DIR = Path(os.environ.get('LEVEL2_FONT_DIR', Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'))
