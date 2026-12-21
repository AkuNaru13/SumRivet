"""Register the dedicated AppContainer once, with explicit user consent."""

import ctypes as c

from .isolation import P, container_sid, sid_text


def register() -> None:
    name = "InvoiceGuard.Private.Parser"
    sid = P()
    result = c.WinDLL("userenv").CreateAppContainerProfile(
        name, name, "Restricted local invoice parser", None, 0, c.byref(sid)
    )
    if result == c.c_long(0x800700B7).value:
        print("Dedicated profile already registered.")
        return
    if result:
        raise OSError(result, "Profile registration failed")
    if sid_text(sid) != sid_text(container_sid()):
        raise RuntimeError("Unexpected profile identity")
    print("Dedicated profile registered.")
    c.windll.advapi32.FreeSid(sid)


if __name__ == "__main__":
    register()
