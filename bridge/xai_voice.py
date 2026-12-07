"""Local xAI credential storage and short-lived voice sessions for the MOTIQ bridge."""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from fastapi import APIRouter, HTTPException, Request


def _windows_protect(data: bytes, *, encrypt: bool) -> bytes:
    import ctypes as c
    from ctypes import wintypes as w

    class Blob(c.Structure):
        _fields_ = [("size", w.DWORD), ("data", c.c_void_p)]

    api = c.WinDLL("crypt32", use_last_error=True)
    transform = api.CryptProtectData if encrypt else api.CryptUnprotectData
    transform.argtypes = [c.POINTER(Blob), c.c_void_p, c.c_void_p, c.c_void_p,
                          c.c_void_p, w.DWORD, c.POINTER(Blob)]
    transform.restype = w.BOOL
    free = c.WinDLL("kernel32").LocalFree
    free.argtypes = [c.c_void_p]
    free.restype = c.c_void_p

    buffer = c.create_string_buffer(data)
    source = Blob(len(data), c.cast(buffer, c.c_void_p))
    result = Blob()
    try:
        # DPAPI encrypts for the current Windows user. No dialogs are allowed in the bridge.
        if not transform(c.byref(source), None, None, None, None, 1, c.byref(result)):
            raise c.WinError(c.get_last_error())
        return c.string_at(result.data, result.size)
    finally:
        c.memset(buffer, 0, len(buffer))
        if result.data:
            c.memset(result.data, 0, result.size)
            free(result.data)


def _write_key(path: Path, key: str) -> None:
    data = key.encode("ascii")
    if os.name == "nt":
        data = _windows_protect(data, encrypt=True)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = None
    try:
        # NamedTemporaryFile opens with owner-only permissions on POSIX. Replace after a complete write.
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            file.write(data)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


async def _mint_token(key: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.post(
                "https://api.x.ai/v1/realtime/client_secrets",
                headers={"Authorization": f"Bearer {key}"},
                json={"expires_after": {"seconds": 120}},
            )
    except httpx.RequestError:
        raise HTTPException(502, "MOTIQ could not reach xAI.") from None

    if response.status_code in (401, 403):
        raise HTTPException(422, "xAI rejected this key or denied access to Grok Voice.")
    if not response.is_success:
        raise HTTPException(502, f"xAI could not start a voice session (HTTP {response.status_code}).")
    try:
        payload = response.json()
    except ValueError:
        raise HTTPException(502, "xAI returned an invalid voice response.") from None
    token = payload.get("value") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(502, "xAI did not return a voice token.")
    return token


def voice_router(path: Path) -> APIRouter:
    router = APIRouter(prefix="/voice")

    @router.get("/key")
    def key_status():
        return {"configured": path.is_file()}

    @router.put("/key")
    async def save_key(request: Request):
        # Parse directly so validation errors never include the submitted credential.
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(400, "Enter a valid xAI API key.") from None
        key = payload.get("key") if isinstance(payload, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]{1,512}", key.strip()):
            raise HTTPException(400, "Enter a valid xAI API key.")
        key = key.strip()
        await _mint_token(key)
        try:
            _write_key(path, key)
        except OSError:
            raise HTTPException(500, "MOTIQ could not store the xAI key on this PC.") from None
        return {"configured": True}

    @router.delete("/key")
    def delete_key():
        try:
            path.unlink(missing_ok=True)
        except OSError:
            raise HTTPException(500, "MOTIQ could not delete the saved xAI key.") from None
        return {"configured": False}

    @router.post("/session")
    async def voice_session():
        try:
            data = path.read_bytes()
            if os.name == "nt":
                data = _windows_protect(data, encrypt=False)
            key = data.decode("ascii")
        except FileNotFoundError:
            raise HTTPException(404, "Save an xAI API key in Settings to use Grok Voice.") from None
        except (OSError, UnicodeError):
            raise HTTPException(500, "MOTIQ could not read the saved xAI key. Save it again in Settings.") from None
        if not re.fullmatch(r"[!-~]{1,512}", key):
            raise HTTPException(500, "The saved xAI key is invalid. Save it again in Settings.")
        return {"value": await _mint_token(key)}

    return router
