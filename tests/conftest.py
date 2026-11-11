"""Load each service's handler.py under a unique module name.

Every service has a file called handler.py, so a plain `import handler` would
collide. AWS calls are never made in these tests; a fake region is set so that
creating boto3 clients at import time works without credentials.
"""
import importlib.util
import os
from pathlib import Path

os.environ.setdefault("AWS_DEFAULT_REGION", "eu-north-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")

ROOT = Path(__file__).resolve().parent.parent


def load(relative_path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
