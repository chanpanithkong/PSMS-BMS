"""Private filesystem storage. Database keys are generated server-side."""
import os
from pathlib import Path
from uuid import uuid4


def root():
    return Path(os.environ.get("PRIVATE_STORAGE", "/var/lib/psms/files"))


def store(data):
    directory = root()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = uuid4().hex
    path = directory / key
    with path.open("xb") as handle:
        try:
            handle.write(data)
        except OSError:
            handle.close()
            path.unlink(missing_ok=True)
            raise
    return key
