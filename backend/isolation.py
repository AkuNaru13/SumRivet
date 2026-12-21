"""Windows worker with no AppContainer capabilities and a one-process job."""

import ctypes as c
import msvcrt
import os
import subprocess
import sys
import threading
from ctypes import wintypes as w
from pathlib import Path

import win32api  # type: ignore[import-untyped]
import win32job as jobs  # type: ignore[import-untyped]
import win32security as security  # type: ignore[import-untyped]

BASE = Path(__file__).resolve().parents[1]
RUNTIME = BASE / ".cache" / "parser"
K = c.WinDLL("kernel32", use_last_error=True)
P = c.c_void_p
SIZE = c.c_size_t


def private(path: Path, *, existing_file: bool = False) -> None:
    if path.is_symlink() or path.is_junction():
        raise ValueError("Unexpected local storage link")
    if existing_file:
        if not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(
                "Expected a private workspace file without additional links."
            )
    else:
        path.mkdir(exist_ok=True)
    token = security.OpenProcessToken(win32api.GetCurrentProcess(), 8)
    who = security.GetTokenInformation(token, security.TokenUser)[0]
    acl = security.ACL()
    for sid in (who, security.ConvertStringSidToSid("S-1-5-18")):
        acl.AddAccessAllowedAceEx(2, 0 if existing_file else 3, 0x1F01FF, sid)
    security.SetNamedSecurityInfo(
        str(path), 1, c.c_long(4 | 0x80000000).value, None, None, acl, None
    )

    actual = security.GetNamedSecurityInfo(str(path), 1, 4).GetSecurityDescriptorDacl()
    if actual.GetAceCount() != 2 or {str(actual.GetAce(i)[2]) for i in range(2)} != {
        str(who),
        str(security.ConvertStringSidToSid("S-1-5-18")),
    }:
        raise PermissionError(
            "Private Windows storage permissions could not be verified."
        )


def container_sid() -> P:
    sid = P()
    hr = c.WinDLL("userenv").DeriveAppContainerSidFromAppContainerName(
        "InvoiceGuard.Private.Parser", c.byref(sid)
    )
    if hr:
        raise OSError(hr, "AppContainer identity unavailable")
    return sid


def sid_text(sid: P) -> str:
    text = w.LPWSTR()
    if not c.windll.advapi32.ConvertSidToStringSidW(sid, c.byref(text)):
        raise c.WinError()
    try:
        return str(text.value)
    finally:
        K.LocalFree(text)


class Startup(c.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("reserved", P),
        ("desktop", P),
        ("title", P),
        ("coords", w.DWORD * 7),
        ("flags", w.DWORD),
        ("show", w.WORD),
        ("extra", w.WORD),
        ("data", P),
        ("stdin", P),
        ("stdout", P),
        ("stderr", P),
        ("attrs", P),
    ]


class Process(c.Structure):
    _fields_ = [("handle", P), ("thread", P), ("pid", w.DWORD), ("tid", w.DWORD)]


class Capabilities(c.Structure):
    _fields_ = [("sid", P), ("caps", P), ("count", w.DWORD), ("reserved", w.DWORD)]


def spawn(
    stdin: int, stdout: int, stderr: int, job: int, probe: bool, xlsx: bool = False
) -> P:
    handles = (P * 3)(stdin, stdout, stderr)
    sid = container_sid()
    caps = Capabilities(sid, None, 0, 0)
    size = SIZE()
    K.InitializeProcThreadAttributeList(None, 2, 0, c.byref(size))
    attrs = c.create_string_buffer(size.value)
    if not K.InitializeProcThreadAttributeList(attrs, 2, 0, c.byref(size)):
        raise c.WinError(c.get_last_error())
    try:
        for key, value in [(0x20002, handles), (0x20009, caps)]:
            if not K.UpdateProcThreadAttribute(
                attrs, 0, key, c.byref(value), c.sizeof(value), None, None
            ):
                raise c.WinError(c.get_last_error())
        si = Startup(
            cb=c.sizeof(Startup),
            flags=256,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            attrs=c.addressof(attrs),
        )
        pi = Process()
        exe = str(RUNTIME / "python.exe")
        cmd = c.create_unicode_buffer(
            subprocess.list2cmdline(
                [exe, "-IB", "xlsx_reader.py"]
                if xlsx
                else [exe, "-IB", "parser.py", "probe" if probe else "parse"]
            )
        )
        env = c.create_unicode_buffer(
            "\0".join(
                f"{k}={os.environ[k]}"
                for k in (
                    "APPDATA",
                    "LOCALAPPDATA",
                    "ProgramData",
                    "SystemDrive",
                    "SystemRoot",
                    "TEMP",
                    "TMP",
                    "USERPROFILE",
                    "windir",
                )
            )
            + "\0OMP_THREAD_LIMIT=1\0\0"
        )
        if not K.CreateProcessW(
            exe,
            cmd,
            None,
            None,
            True,
            0x08080404,
            env,
            str(RUNTIME),
            c.byref(si),
            c.byref(pi),
        ):
            raise c.WinError(c.get_last_error())
        if not K.AssignProcessToJobObject(P(job), P(pi.handle)):
            K.TerminateProcess(P(pi.handle), 1)
            raise c.WinError(c.get_last_error())
        K.ResumeThread(P(pi.thread))
        K.CloseHandle(P(pi.thread))
        return P(pi.handle)
    finally:
        K.DeleteProcThreadAttributeList(attrs)
        c.windll.advapi32.FreeSid(sid)


def run(
    payload: bytes,
    probe: bool = False,
    cancel: threading.Event | None = None,
    *,
    xlsx: bool = False,
) -> bytes:
    if sys.platform != "win32":
        raise RuntimeError("Windows isolation required")
    job = jobs.CreateJobObject(None, "")
    info = jobs.QueryInformationJobObject(job, 9)
    info["BasicLimitInformation"].update(LimitFlags=0x2108, ActiveProcessLimit=1)
    info["ProcessMemoryLimit"] = 512 * 1024**2
    jobs.SetInformationJobObject(job, 9, info)
    ri, wi = os.pipe()
    ro, wo = os.pipe()
    try:
        os.set_inheritable(ri, True)
        os.set_inheritable(wo, True)
        # Python startup warnings can precede the worker's binary or JSON reply.
        # Never mix diagnostics with that reply or log private document data.
        with open(os.devnull, "wb") as diagnostics:
            os.set_inheritable(diagnostics.fileno(), True)
            proc = spawn(
                msvcrt.get_osfhandle(ri),
                msvcrt.get_osfhandle(wo),
                msvcrt.get_osfhandle(diagnostics.fileno()),
                int(job),
                probe,
                xlsx,
            )
    except OSError:
        os.close(wi)
        os.close(ro)
        raise
    finally:
        os.close(ri)
        os.close(wo)
    result = bytearray()

    errors: list[OSError] = []

    def write() -> None:
        try:
            with os.fdopen(wi, "wb") as buf:
                buf.write(payload)
        except OSError as exc:
            errors.append(exc)

    def read() -> None:
        try:
            with os.fdopen(ro, "rb") as buf:
                while block := buf.read(65536):
                    result.extend(block)
                    if len(result) > 48 * 1024**2:
                        jobs.TerminateJobObject(job, 1)
                        return
        except OSError as exc:
            errors.append(exc)

    threads = [threading.Thread(target=f) for f in (read, write)]
    for t in threads:
        t.start()
    try:
        for _ in range(600):
            if cancel and cancel.is_set():
                raise InterruptedError()
            if K.WaitForSingleObject(proc, 100) == 0:
                break
        else:
            raise TimeoutError()
        code = w.DWORD()
        if not K.GetExitCodeProcess(proc, c.byref(code)) or code.value:
            raise RuntimeError(f"Worker failed ({code.value})")
    finally:
        jobs.TerminateJobObject(job, 1)
        K.CloseHandle(proc)
        for t in threads:
            t.join()
        job.Close()
    if errors:
        raise errors[0]
    return bytes(result)


def verify() -> bool:
    import json
    import select
    import socket

    for filename in ("parser.py", "decode.py", "xlsx_reader.py"):
        if (BASE / "backend" / filename).read_bytes() != (
            RUNTIME / filename
        ).read_bytes():
            raise RuntimeError(
                "Stale worker. Run python -m backend.prepare with the project virtual environment."
            )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        payload = json.dumps(
            [str(BASE / "README.md"), listener.getsockname()[1]]
        ).encode()
        file, network, child = json.loads(run(payload, probe=True))
        return (
            file in (5, 13)
            and network in (13, 10013, "TimeoutError")
            and not select.select([listener], [], [], 0)[0]
            and child in (5, 1816)
        )
