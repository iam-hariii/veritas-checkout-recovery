"""Run after saleor6.py setup. Clean up with saleor6.py down."""
from pathlib import Path
import subprocess
import sys

subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("saleor6.py")), "run7"], check=True)
