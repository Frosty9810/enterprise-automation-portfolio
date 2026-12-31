"""Publish a verified capture into a new directory, writing its receipt last."""

import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path


def _remove_owned(path, original, directory):
    try:
        current = path.lstat()
        if not os.path.samestat(current, original):
            return
        if directory:
            path.rmdir()  # A collaborator's file makes this fail without touching it.
        elif (current.st_size, current.st_mtime_ns) == (original.st_size, original.st_mtime_ns):
            path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        print(f"Retained capture path during cleanup: {path}", file=sys.stderr)


@contextmanager
def staged_capture(destination, marker):
    destination = Path(destination)
    destination.mkdir(mode=0o700)  # Exclusive reservation, including empty destinations.
    owned = [(destination, destination.lstat(), True)]
    try:
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
            stage = Path(temporary)
            yield stage
            if not os.path.samestat(destination.lstat(), owned[0][1]):
                raise FileExistsError(f"Reserved capture directory was replaced: {destination}")
            receipt = stage / marker
            if not receipt.is_file():
                raise ValueError(f"Capture lacks completion marker: {marker}")
            # Sorting paths places a directory before its descendants. The marker goes last.
            for source in sorted(stage.rglob("*"), key=lambda p: (p == receipt, p.parts)):
                target = destination / source.relative_to(stage)
                if source.is_dir():
                    target.mkdir()
                    owned.append((target, target.lstat(), True))
                else:
                    data = source.read_bytes()
                    with target.open("xb") as output:
                        try:
                            output.write(data)
                            output.flush()
                        finally:
                            owned.append((target, os.fstat(output.fileno()), False))
    except BaseException:
        for entry in reversed(owned):
            _remove_owned(*entry)
        raise
