"""Keep the panel's photo folder in step with a Nextcloud share (read-only link + password).

Run hourly by hermes-panel-photos.timer as the panel user, or now with: sudo panel-cal photos
Secrets (secrets.env): PHOTOS_SHARE_URL (https://host/s/TOKEN), PHOTOS_SHARE_PASSWORD.

- Walks the shared folder and its subfolders over public WebDAV.
- New or changed images are downloaded, turned upright (EXIF) and shrunk to fit the
  screen, then saved as JPEG in /var/lib/hermes-panel/photos/nextcloud/.
- Photos removed from the share are removed from that folder. Nothing else is touched.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit

import httpx

PHOTO_ROOT = Path(os.environ.get("PANEL_PHOTOS", "/var/lib/hermes-panel/photos"))
OUT = PHOTO_ROOT / "nextcloud"
MANIFEST = OUT / ".manifest.json"
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
MAX_W, MAX_H = 2560, 1440          # largest screen planned (27" QHD)
DAV = "{DAV:}"


def log(msg: str) -> None:
    print(msg, flush=True)


def share_endpoints(url: str, password: str) -> list[tuple[str, tuple[str, str]]]:
    """Nextcloud has two public WebDAV entry points; try the current one, then the legacy one."""
    u = urlsplit(url.strip())
    token = u.path.rstrip("/").split("/")[-1]
    base = f"{u.scheme}://{u.netloc}"
    return [
        (f"{base}/public.php/dav/files/{token}", ("anonymous", password)),
        (f"{base}/public.php/webdav", (token, password)),
    ]


def propfind(client: httpx.Client, url: str) -> list[tuple[str, bool, str]]:
    """List one folder: (href, is_folder, etag)."""
    r = client.request("PROPFIND", url, headers={"Depth": "1"})
    r.raise_for_status()
    out = []
    for resp in ET.fromstring(r.content).iter(f"{DAV}response"):
        href = resp.findtext(f"{DAV}href") or ""
        prop = resp.find(f"{DAV}propstat/{DAV}prop")
        is_dir = prop is not None and prop.find(f"{DAV}resourcetype/{DAV}collection") is not None
        etag = (prop.findtext(f"{DAV}getetag") if prop is not None else "") or ""
        out.append((href, is_dir, etag.strip('"')))
    return out


def walk(client: httpx.Client, root_url: str) -> dict[str, tuple[str, str]]:
    """All images under the share: {relative path: (absolute url, etag)}."""
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(root_url))
    root_path = urlsplit(root_url).path.rstrip("/") + "/"
    found: dict[str, tuple[str, str]] = {}
    todo = [root_url.rstrip("/") + "/"]
    while todo:
        folder = todo.pop()
        for href, is_dir, etag in propfind(client, folder):
            path = urlsplit(href).path
            if path.rstrip("/") + "/" == urlsplit(folder).path:
                continue  # the folder itself
            rel = unquote(path[len(root_path):]) if path.startswith(root_path) else unquote(path)
            if any(part.startswith(".") for part in rel.split("/")):
                continue
            if is_dir:
                todo.append(origin + path)
            elif Path(rel).suffix.lower() in EXTS:
                found[rel] = (origin + path, etag)
    return found


def shrink(data: bytes) -> bytes:
    from PIL import Image, ImageOps

    try:
        import pillow_heif  # iPhone HEIC
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((MAX_W, MAX_H))
        if im.mode != "RGB":
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85, optimize=True, progressive=True)
        return buf.getvalue()


def main() -> int:
    url = os.environ.get("PHOTOS_SHARE_URL", "")
    pw = os.environ.get("PHOTOS_SHARE_PASSWORD", "")
    if not url:
        log("photos: no PHOTOS_SHARE_URL set (sudo panel-cal secret photos) - nothing to do")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        manifest: dict[str, dict] = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        manifest = {}

    remote = None
    for endpoint, auth in share_endpoints(url, pw):
        try:
            with httpx.Client(auth=auth, timeout=60, follow_redirects=True) as client:
                remote = walk(client, endpoint)
                break
        except httpx.HTTPStatusError as exc:
            log(f"photos: {endpoint} -> HTTP {exc.response.status_code}")
        except httpx.HTTPError as exc:
            log(f"photos: {endpoint} -> {exc}")
    if remote is None:
        log("photos: could not read the share (check link and password); keeping current photos")
        return 1

    added = updated = removed = failed = 0
    with httpx.Client(auth=auth, timeout=120, follow_redirects=True) as client:
        for rel, (file_url, etag) in sorted(remote.items()):
            old = manifest.get(rel)
            if old and old.get("etag") == etag and (OUT / old["file"]).exists():
                continue
            try:
                r = client.get(file_url)
                r.raise_for_status()
                jpg = shrink(r.content)
            except Exception as exc:  # noqa: BLE001 - one bad file must not stop the rest
                log(f"photos: skipped {rel}: {exc}")
                failed += 1
                continue
            name = hashlib.sha1(rel.encode()).hexdigest()[:16] + ".jpg"
            tmp = OUT / (name + ".tmp")
            tmp.write_bytes(jpg)
            tmp.replace(OUT / name)
            manifest[rel] = {"etag": etag, "file": name}
            updated += bool(old)
            added += not old

    for rel in [k for k in manifest if k not in remote]:
        (OUT / manifest[rel]["file"]).unlink(missing_ok=True)
        del manifest[rel]
        removed += 1

    tmp = MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    tmp.replace(MANIFEST)
    log(f"photos: {len(manifest)} on the panel ({added} new, {updated} changed, {removed} removed, {failed} skipped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
