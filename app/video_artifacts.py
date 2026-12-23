"""Match the H5 gateway's artifact IDs without reading the video contents."""
import hashlib
import json
from pathlib import Path
import sys


def artifacts(names):
    root = Path.home() / 'Videos' / 'Raytone'
    result = {}
    for name in names:
        try:
            path = Path(name).resolve(strict=True)
            if path.is_relative_to(root) and path.suffix == '.mp4' and path.is_file():
                result[name] = hashlib.sha256(str(path).encode()).hexdigest()
        except (OSError, RuntimeError, ValueError):
            continue
    return result


if __name__ == '__main__':
    print(json.dumps(artifacts(sys.argv[1:])))
