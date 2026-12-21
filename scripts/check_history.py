"""Small local guard for common credentials. Never print matching content."""

import re
import subprocess
from pathlib import Path

SIGNATURES = re.compile(
    rb"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|AKIA[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{36}|sk-(?:live|proj)-[A-Za-z0-9_-]{20,}"
)
ASSIGNMENT = re.compile(
    rb"""(?i)\b(?:password|api_key|access_token|client_secret|recovery_passphrase)\s*[:=]\s*["']([^"'\r\n]{12,})["']"""
)


def flagged(data: bytes) -> bool:
    return bool(SIGNATURES.search(data)) or any(
        not re.search(rb"synthetic|fixture|example|test", v.lower())
        for v in ASSIGNMENT.findall(data)
    )


def main() -> None:
    ignored = subprocess.check_output(
        ["git", "ls-files", "-ci", "--exclude-per-directory=.gitignore", "-z"]
    )
    if ignored:
        raise SystemExit(
            "Tracked files match project exclusions. Review staging locally."
        )
    hits = 0
    count = 0
    ids = subprocess.check_output(
        ["git", "rev-list", "--objects", "--all", "--no-object-names"]
    ).splitlines()
    with subprocess.Popen(
        ["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as git:
        assert git.stdin and git.stdout
        for oid in ids:
            git.stdin.write(oid + b"\n")
            git.stdin.flush()
            actual, kind, size = git.stdout.readline().split()
            if actual != oid or int(size) > 64 * 1024**2:
                raise ValueError("Unexpected object. Review manually.")
            data = git.stdout.read(int(size))
            if len(data) != int(size) or git.stdout.read(1) != b"\n":
                raise ValueError("Incomplete Git object.")
            if kind in (b"blob", b"commit", b"tag"):
                count += 1
                if flagged(data):
                    print("Review object", oid.decode("ascii"))
                    hits += 1
        git.stdin.close()
        if git.wait():
            raise RuntimeError("History unavailable")
    staged = subprocess.check_output(
        ["git", "diff", "--cached", "--diff-filter=ACMRT", "--name-only", "-z"]
    )
    for name in filter(None, staged.split(bytes(1))):
        if flagged(subprocess.check_output(["git", "show", ":" + name.decode()])):
            print("Review staged file for possible credentials.")
            hits += 1
    files = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\0")
    for name in filter(None, files):
        path = Path(name.decode())
        if path.is_symlink() or path.is_junction():
            raise ValueError("Unexpected link")
        if path.is_file() and flagged(path.read_bytes()):
            print("Review tracked file", path)
            hits += 1
    print(
        f"Checked {count} reachable objects plus staged and tracked files. Flags: {hits}"
    )
    if hits:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
