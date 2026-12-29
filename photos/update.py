#!/usr/bin/env python3
"""Rebuild the photo gallery on the misc page (macOS only, nothing to install).

1. Put full-size photos in photos/originals/ (git ignores this folder)
2. Run: python3 photos/update.py
3. Optionally edit photos/captions.txt and run it again

Photos are shown by date taken, newest first (see NEWEST_FIRST below).

Makes small web copies with camera/GPS metadata removed, then rewrites the
gallery in misc/index.html between the GALLERY START and GALLERY END comments.
"""
import html
import re
import struct
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

PHOTOS = Path(__file__).resolve().parent
ORIGINALS = PHOTOS / "originals"
CAPTIONS = PHOTOS / "captions.txt"
PAGE = PHOTOS.parent / "misc" / "index.html"
SIZES = {"thumb": (1000, 78), "large": (2200, 82)}  # longest side in px, JPEG quality
TYPES = {".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff"}
SRGB = "/System/Library/ColorSync/Profiles/sRGB Profile.icc"
NEWEST_FIRST = True
START, END = "<!-- GALLERY START -->", "<!-- GALLERY END -->"


def sips(*args):
    r = subprocess.run(["sips", *map(str, args)], capture_output=True, text=True)
    if r.returncode or "Error" in r.stderr:
        sys.exit(f"sips failed: {r.stderr.strip()}")
    return r.stdout


def date_taken(path):
    """When the photo was taken, as sortable UTC text, or "" if unknown.

    Uses Spotlight because sips only reports the last edit/export date.
    """
    r = subprocess.run(["mdls", "-raw", "-name", "kMDItemContentCreationDate", str(path)],
                       capture_output=True, text=True)
    return r.stdout.strip() if re.match(r"\d{4}-", r.stdout) else ""


def segments(data):
    """Yield (marker, bytes) for each JPEG header segment, then (None, the rest)."""
    pos = 2
    while data[pos + 1] != 0xDA:
        end = pos + 2 + struct.unpack(">H", data[pos + 2:pos + 4])[0]
        yield data[pos + 1], data[pos:end]
        pos = end
    yield None, data[pos:]


def orientation(data):
    for marker, seg in segments(data):
        if marker == 0xE1 and seg[4:10] == b"Exif\0\0":
            tiff = seg[10:]
            e = "<" if tiff[:2] == b"II" else ">"
            ifd = struct.unpack(e + "I", tiff[4:8])[0]
            for i in range(struct.unpack(e + "H", tiff[ifd:ifd + 2])[0]):
                entry = tiff[ifd + 2 + 12 * i:][:12]
                if struct.unpack(e + "H", entry[:2])[0] == 0x0112:
                    return struct.unpack(e + "H", entry[8:10])[0]
    return 1


def strip_metadata(data):
    """Drop EXIF/XMP/IPTC/comments; keep the color profile (APP2 ICC)."""
    out = data[:2]
    for marker, seg in segments(data):
        app = marker is not None and 0xE1 <= marker <= 0xEF
        keep = marker == 0xEE or (marker == 0xE2 and seg[4:15] == b"ICC_PROFILE")
        if marker != 0xFE and (not app or keep):
            out += seg
    # Anything after the end-of-image marker (e.g. an embedded preview) goes too.
    return out[:out.rfind(b"\xff\xd9") + 2]


def convert(src, dest, longest, quality):
    dims = sips("-g", "pixelWidth", "-g", "pixelHeight", src)
    biggest = max(int(n) for n in re.findall(r"pixel\w+: (\d+)", dims))
    tmp = dest.with_name(".tmp-" + dest.name)
    try:
        sips("-s", "format", "jpeg", "-s", "formatOptions", quality, "--matchTo", SRGB,
             "-Z", min(longest, biggest), src, "--out", tmp)
        turn = {3: 180, 6: 90, 8: 270}.get(orientation(tmp.read_bytes()))
        if turn:
            tmp.write_bytes(strip_metadata(tmp.read_bytes()))
            sips("-s", "formatOptions", quality, "-r", turn, tmp)
        dest.write_bytes(strip_metadata(tmp.read_bytes()))
    finally:
        tmp.unlink(missing_ok=True)


def main():
    ORIGINALS.mkdir(exist_ok=True)
    found = {p.name: p for p in sorted(ORIGINALS.iterdir())
             if p.suffix.lower() in TYPES and not p.name.startswith(".")}

    text = CAPTIONS.read_text() if CAPTIONS.exists() else ""
    entries = {}
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, _, caption = line.partition("|")
            entries[name.strip()] = caption.strip()
    for name in found:
        entries.setdefault(name, "")

    dates = {n: date_taken(found[n]) if n in found else "" for n in entries}
    # Undated photos go last, in captions.txt order.
    order = sorted((n for n in entries if dates[n]), key=dates.get, reverse=NEWEST_FIRST)
    for name in entries:
        if not dates[name]:
            print(f"no date for {name}: placing it at the end")
            order.append(name)

    # Keep captions.txt in the same order as the page, with its # notes at the top.
    notes = [line for line in text.splitlines() if line.lstrip().startswith("#")]
    listing = "\n".join(notes + [""] + [f"{n} | {entries[n]}" for n in order]) + "\n"
    if listing != text:
        CAPTIONS.write_text(listing)

    items, used = [], set()
    for name in order:
        caption = entries[name]
        out = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name).stem).strip("-") + ".jpg"
        if out in used:
            sys.exit(f"Two photos would both become {out}; please rename {name}.")
        for size, (longest, quality) in SIZES.items():
            dest = PHOTOS / size / out
            dest.parent.mkdir(exist_ok=True)
            src = found.get(name)
            if src and (not dest.exists() or dest.stat().st_mtime < src.stat().st_mtime):
                print(f"resizing {name} ({size})")
                convert(src, dest, longest, quality)
        thumb = PHOTOS / "thumb" / out
        if not (thumb.exists() and (PHOTOS / "large" / out).exists()):
            print(f"skipping {name}: not in photos/originals/")
            continue
        used.add(out)
        info = sips("-g", "pixelWidth", "-g", "pixelHeight", thumb)
        w, h = (int(n) for n in re.findall(r"pixel\w+: (\d+)", info))
        cap = html.escape(caption)
        items.append(
            f'\t\t\t\t\t\t<a href="/photos/large/{quote(out)}" style="--ratio: {w / h:.4f}" data-caption="{cap}">'
            f'<img src="/photos/thumb/{quote(out)}" width="{w}" height="{h}" '
            f'alt="{cap or "Photo"}" loading="lazy" /></a>')

    page = PAGE.read_text()
    if page.count(START) != 1 or page.count(END) != 1:
        sys.exit(f"Could not find the gallery comments in {PAGE}")
    before, rest = page.split(START)
    after = rest.split(END)[1]
    PAGE.write_text(before + START + "\n" + "".join(i + "\n" for i in items)
                    + "\t\t\t\t\t\t" + END + after)
    print(f"{len(items)} photos in the gallery")


if __name__ == "__main__":
    main()
