#!/usr/bin/env python3
"""Potassium Patcher CLI.

Usage: PotassiumPatcherCLI.exe --dir <potassium dir> [--silent] [--status] [--uninstall]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import PotassiumPatcher


if __name__ == "__main__":
    raise SystemExit(PotassiumPatcher.main(sys.argv[1:]))
