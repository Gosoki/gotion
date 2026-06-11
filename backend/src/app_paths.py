# -*- coding: utf-8 -*-
"""应用路径工具"""
import os
import sys
from pathlib import Path


def backend_root() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent


def backend_root_str() -> str:
    return str(backend_root())
