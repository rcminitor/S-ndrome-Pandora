import os
import sys
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import uvicorn

uvicorn.run("api:app", host="127.0.0.1", port=8000, log_level="warning")
