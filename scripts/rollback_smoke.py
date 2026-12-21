"""Side-by-side synthetic rehearsal between M24 and M25 test installations only."""

import argparse
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIOUS = "6068cfe15c400d2880803f66c0add211f1a9c03fdf003641ac9e17d259ab0288"


def verified(root: Path, manifest: str) -> Path:
    root = root.resolve(strict=True)
    if not root.is_relative_to((ROOT / ".tmp").resolve()) or root.name != "SumRivet":
        raise ValueError("Expected a project-local test installation")
    raw = (root / "SHA256SUMS").read_bytes()
    if sha256(raw).hexdigest() != manifest:
        raise ValueError("Unexpected build")
    for line in raw.decode("ascii").splitlines():
        fingerprint, name = line.split("  ", 1)
        path = (root / name).resolve(strict=True)
        if (
            not path.is_relative_to(root)
            or sha256(path.read_bytes()).hexdigest() != fingerprint
        ):
            raise ValueError("Installed contents changed")
    return root


SCENARIO = """
import sys,os
from pathlib import Path
sys.path.insert(0,os.getcwd())
from backend.db import database,client_lock,INSERT
from backend.sample import sample
from backend.gst_history import save,entries
from backend.reconciliation import Reconcile,reconcile
from backend.gst_workflow import append,Update,timeline
from backend.gst_management import management,workbook
from datetime import date
from hashlib import sha256
action=sys.argv[1]
root=Path(sys.argv[2])
fixtures=Path(sys.argv[3])
original=root/'client-before'
store=original/'store.sqlite'
old='synthetic-before-only'
new='synthetic-after-only'
recovery='synthetic-recovery-only'
if action=='before':
    original.mkdir()
    with client_lock(original):
        engine=database(store,old)
        comparison=reconcile(Reconcile.model_validate(dict(form='GSTR-2B',statement=(fixtures/'gstr2b.json').read_text(),register=(fixtures/'register.csv').read_text())))
        assert save(engine,comparison,True).status_code==201
        with engine.begin() as c:
            c.exec_driver_sql("INSERT INTO document(id,created,kind,digest,mime,state,job,request_key) VALUES('id','demo','invoice','demo','application/pdf','review','job','key')")
            c.exec_driver_sql(INSERT['asset'],('id',0,sample()))
            [entry]=entries(c)
            assert append(c,entry['id'],0,Update(version=0,reviewer='Example',note='Before upgrade',status='In review',due='')).status_code==201
        engine.dispose()
elif action=='upgrade':
    from backend.recovery import backup,restore
    archive=backup(root,'before','checkpoint',old,recovery)
    current=restore(root,'checkpoint','current',new,recovery)
    engine=database(current/'store.sqlite',new)
    with engine.begin() as c:
        [entry]=entries(c)
        assert append(c,entry['id'],0,Update(version=1,reviewer='Example',note='After upgrade',status='In review',due='')).status_code==201
    engine.dispose()
    restore(root,'checkpoint','rollback',new,recovery)
else:
    source=root/('client-rollback' if action=='rollback' else 'client-current')
    path=source/'store.sqlite'
    assert path.is_file()
    engine=database(path,new)
    with engine.begin() as c:
        assert c.exec_driver_sql("PRAGMA integrity_check").scalar_one()=='ok'
        assert c.exec_driver_sql("SELECT reveal(data,'asset',document,page) FROM asset").scalar_one()==sample()
        [entry]=entries(c)
        notes=[e.note for e in timeline(c,entry['id'],0)]
        assert notes==(['Before upgrade'] if action=='rollback' else ['Before upgrade','After upgrade'])
        today=date.today()
        assert workbook(management(c,today.replace(day=1),today)).startswith(b'PK')
    engine.dispose()
print(action,'verified')
"""


def rehearse(previous: Path, current: Path, manifest: str) -> None:
    prior = verified(previous, PREVIOUS)
    latest = verified(current, manifest)
    if prior == latest:
        raise ValueError("Choose two separate installations")
    with tempfile.TemporaryDirectory(dir=ROOT / ".tmp") as scratch:
        original = Path(scratch) / "client-before/store.sqlite"
        before = b""
        for phase, folder in [
            ("before", prior),
            ("upgrade", latest),
            ("rollback", prior),
            ("current", latest),
        ]:
            subprocess.run(
                [
                    str(folder / ".venv/Scripts/python.exe"),
                    "-I",
                    "-B",
                    "-c",
                    SCENARIO,
                    phase,
                    scratch,
                    str(ROOT / "examples/gst"),
                ],
                cwd=folder,
                check=True,
                timeout=120,
            )
            fingerprint = sha256(original.read_bytes()).digest()
            if before and fingerprint != before:
                raise RuntimeError("Original changed")
            before = fingerprint


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("manifest")
    args = parser.parse_args()
    rehearse(args.previous, args.current, args.manifest)
