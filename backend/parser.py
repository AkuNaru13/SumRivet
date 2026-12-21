import json
import sys
from pathlib import Path


def probe() -> None:
    import socket
    import subprocess
    from collections.abc import Callable

    file, port = json.loads(sys.stdin.buffer.read())
    result: list[int | str] = []
    actions: list[Callable[[], object]] = [
        lambda: Path(file).read_bytes(),
        lambda: socket.create_connection(("127.0.0.1", port), timeout=2),
        lambda: subprocess.run([sys.executable, "-V"], check=False),
    ]
    for action in actions:
        try:
            action()
            result.append(0)
        except OSError as e:
            result.append(e.winerror or e.errno or type(e).__name__)
    print(json.dumps(result))


if __name__ == "__main__":
    if sys.argv[1] == "probe":
        probe()
    elif sys.argv[1] == "parse":
        from decode import parse  # type: ignore[import-not-found]

        sys.stdout.buffer.write(parse(sys.stdin.buffer.read()))
