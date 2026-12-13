"""UTF-8 across live command line entry points and inherited child streams."""
import os
import sys

def utf8_env():
    return dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8:backslashreplace")

if sys.argv[0] == "-m":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
