"""Coordinate model requests and package replacement in the desktop user's session."""
import fcntl
import os
from pathlib import Path


class BusyError(RuntimeError):
    pass


def acquire(*, update=False):
    directory = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "raytone-models"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    stream = (directory / "activity.lock").open("a")
    try:
        mode = fcntl.LOCK_EX if update else fcntl.LOCK_SH
        fcntl.flock(stream, mode | fcntl.LOCK_NB)
    except BlockingIOError:
        stream.close()
        raise BusyError("A model request or an update is in progress. Try again when it finishes.") from None
    return stream
