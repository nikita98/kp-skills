#!/usr/bin/env python3
"""Print instructions of the skill: a file, several files or one section. Agents use it instead of opening the files.

  python read.py ideas                       a file by its short name
  python read.py ideas "Из видео"            one section, by the beginning of its title or by its number
  python read.py kp-video/setup "Студия"     instructions of the skill kp-video
  python read.py live-posts --part 2         the next part of a long file
  python read.py --list                      all files with their sections

Python 3.10+, stdlib only.
"""
import sys
from pathlib import Path

import kpvideo

sys.path.insert(0, str(kpvideo.SCRIPTS))  # read.py of kp-video has the same name as this file

if __name__ == "__main__":
    import read
    sys.exit(read.main(Path(__file__).resolve().parent.parent / "references"))
