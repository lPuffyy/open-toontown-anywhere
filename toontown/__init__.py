"""Toontown game code, using the bundled Python OTP and Toontown classes."""

import os
import sys

if 'direct' not in sys.modules:
    _overlay_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'docker', 'overlay'))
    if os.path.isdir(_overlay_dir) and _overlay_dir not in sys.path:
        sys.path.insert(0, _overlay_dir)
    del _overlay_dir

from otpy.install import install as _install_otpy

_install_otpy()
del _install_otpy
