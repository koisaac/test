"""Publish checkpoints without replacing a file another Windows process may be reading."""

import json
import re
from time import sleep


def replace_with_retry(source, destination):
    # Windows scanners can also briefly hold the *source* after close().
    for delay in (.05, .1, .2, .4, .8, 1, 2, 3, 5):
        try:
            return source.replace(destination)
        except PermissionError:
            sleep(delay)
    return source.replace(destination)


def snapshots(folder):
    # Keep the original checkpoint.bin readable for runs started before versioning.
    for path in folder.iterdir():
        if path.name == "checkpoint.bin" or re.fullmatch(r"checkpoint-[0-9]{12}\.bin", path.name):
            yield path


def latest(folder):
    # Zero-padded names sort by step. The old unnumbered file predates all of them.
    return max(snapshots(folder), key=lambda p: p.stem, default=None)


def saved_steps(folder):
    if not folder.is_dir():
        return 0
    path = latest(folder)
    if path is None:
        return 0
    if path.name == "checkpoint.bin":
        try:
            with path.open("rb") as stream:
                return json.loads(stream.readline())["step"]
        except FileNotFoundError:
            # The first numbered checkpoint may have just superseded the legacy file.
            path = latest(folder)
            if path is None:
                return 0
    return int(path.stem.split("-")[1])


def discard_old(folder, keep=None):
    # Only the writer holding the batch lock calls this, after publishing a new
    # checkpoint or the final summary. Retry locked leftovers at the next save.
    for path in snapshots(folder):
        if path != keep:
            try:
                path.unlink(missing_ok=True)
            except PermissionError:
                pass


def publish(staged, step):
    target = staged.with_name(f"checkpoint-{step:012d}.bin")
    replace_with_retry(staged, target)
    discard_old(target.parent, keep=target)
    return target
