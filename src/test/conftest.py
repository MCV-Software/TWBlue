"""Prepare what main.py sets up before the application modules can be imported."""
import builtins
import os
import platform

arch = "x64" if platform.architecture()[0] == "64bit" else "x86"
vlc_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "windows-dependencies", arch))
os.environ.setdefault("PYTHON_VLC_MODULE_PATH", vlc_path)
os.environ.setdefault("PYTHON_VLC_LIB_PATH", os.path.join(vlc_path, "libvlc.dll"))

# Several modules translate strings at import time.
if not hasattr(builtins, "_"):
    builtins._ = lambda text: text
