"""Shared test setup: put the project root on the path and set default API keys."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("API_KEYS", "dev-key-dkfz,dev-key-ukhd,dev-key-embl")
