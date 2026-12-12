import os
import sys

# Make the project root importable when Vercel invokes this function.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app, init_db

# Ensure tables exist when a serverless instance starts.
init_db()
