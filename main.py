"""
NDT Data Quality Inspector — Entry Point

Run (development): python main.py
Run (packaged):    double-click NDT Inspector.exe
"""

import sys
import os
from multiprocessing import freeze_support

# When packaged by PyInstaller, set correct base path
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
    os.chdir(BASE_DIR)
    sys.path.insert(0, BASE_DIR)
    if hasattr(sys, '_MEIPASS'):
        sys.path.insert(0, sys._MEIPASS)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, BASE_DIR)

from app import run, VERSION

if __name__ == "__main__":
    freeze_support()  # MUST be first statement in main guard (NiceGUI docs)
    if not getattr(sys, 'frozen', False):
        print("=" * 60)
        print(f"  NDT Data Quality Inspector v{VERSION}")
        print("  Pipe Integrity Assessment Tool")
        print("=" * 60)
        print()
        print("Starting application...")
        print("A browser window will open at http://localhost:8090")
        print()
        print("Press Ctrl+C to stop the server.")
        print()
    run()