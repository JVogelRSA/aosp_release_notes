#!/usr/bin/env python3
"""Checks every v1/<device>/<channel>.json against the rules Software Updater relies on.

Standard library only, so it runs anywhere CI or a laptop has Python 3. It enforces the
same rules as schema/release-notes.v1.schema.json plus the ones a JSON Schema can't
express: file name and folder match the content, versions are unique and newest first.

Usage: scripts/validate.py [files...]   (defaults to every v1/*/*.json except the ui-*.json word files)
"""

import datetime
import json
import pathlib
import re
import struct
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
# The only channels Software Updater reads.
CHANNELS = {"alpha", "stable"}
# Also customer builds: 0.9.9.669.customer.2 (19 Nov 2026)
VERSION = re.compile(r"^\d+\.\d+\.\d+(\.\d+)*(-[0-9A-Za-z.]+|\.[A-Za-z][0-9A-Za-z.]*)?$")
DEVICE = re.compile(r"^[a-z0-9_]+$")
SECTION_TYPE = re.compile(r"^[a-z][a-z0-9_]*$")
# Pictures in a section ("media"): an https URL, or a path in this repo. Software Updater from
# 10.35 shows them; older apps ignore the field.
MEDIA_URL = re.compile(r"^(https://[^/\s]+/\S*|(?![a-zA-Z][a-zA-Z0-9+.-]*:)(?!/)\S+)$")
MEDIA_TYPES = {"webp", "gif", "png", "jpg", "jpeg", "image"}
MEDIA_FIELDS = {"url", "type", "alt", "after_item", "width", "height"}
MAX_MEDIA = 4
# The app refuses a picture over 8 MB.
MAX_MEDIA_BYTES = 8 * 1024 * 1024
# Feature cards ("features" on a release): the top 1 to 6 things in a build, each a short name,
# one sentence and a looping picture. Software Updater from the release-notes-cards build shows
# them as cards; older apps ignore the field and show the plain lines in the sections.
FEATURE_FIELDS = {"title", "text", "more", "covers", "media"}
FEATURE_MEDIA_FIELDS = {"url", "type", "alt", "width", "height", "invert_in_dark"}
MAX_FEATURES = 6
MAX_FEATURE_TITLE = 24
MAX_FEATURE_TEXT = 60
MAX_FEATURE_MORE = 160
# A card's picture is a short loop: 1 MB each and 4 MB for a release keep the first open quick.
MAX_FEATURE_MEDIA_BYTES = 1024 * 1024
MAX_FEATURE_MEDIA_BYTES_PER_RELEASE = 4 * 1024 * 1024
# A card's animation is a short loop: 3 to 8 seconds. Every loop on screen is decoded on one
# shared thread in the app, which plays slow instead of skipping frames, so a frame stays up
# 50 ms or longer (20 frames a second at most) and a loop has 150 stored frames at most.
MIN_FEATURE_LOOP_MS = 3000
MAX_FEATURE_LOOP_MS = 8000
MIN_FEATURE_FRAME_MS = 50
MAX_FEATURE_FRAMES = 150
# The app plays an animation at its own size up to 1024 px each way. A larger one is shrunk as
# it is read, which leaves trails of old outlines when it moves, so none goes in the feed.
MAX_ANIMATION_SIDE = 1024
# With cards, the release's title is the biggest line in the window.
MAX_FEATURED_TITLE = 40


def version_key(version):
    # Same ordering as Software Updater's BuildInfoUtils.compareVersions: digit runs, left to right.
    return [int(part) for part in re.findall(r"\d+", version)]


def internal_twin(version, previous):
    # Internal builds read the alpha file, and the app finds a build's release by its exact version.
    # So an internal build with the same number as an alpha build gets its own release, right under
    # that alpha release: 1.0.18-internal.10.46 under 1.0.18-alpha.10.46. The beta line (1.0.19 and
    # later) reads the alpha file too, so the same holds under a beta release:
    # 1.0.19-internal.10.47 under 1.0.19-beta.10.47.
    for tag in ("-alpha.", "-beta."):
        if tag in previous and version == previous.replace(tag, "-internal.", 1):
            return True
    return False


def is_date(value):
    if not isinstance(value, str):
        return False
    try:
        datetime.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def non_empty_string(value):
    return isinstance(value, str) and value.strip() != ""


def check(path):
    errors = []

    def err(where, message):
        errors.append(f"{path.relative_to(ROOT)}: {where}: {message}")

    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        err("file", f"not valid JSON ({e})")
        return errors
    if not isinstance(doc, dict):
        err("file", "top level must be an object")
        return errors

    if doc.get("schemaVersion") != 1:
        err("schemaVersion", "must be 1 for files under v1/")
    if not non_empty_string(doc.get("product")):
        err("product", "required")
    device = doc.get("device")
    if not (isinstance(device, str) and DEVICE.match(device)):
        err("device", "required, lowercase ro.product.device")
    elif device != path.parent.name:
        err("device", f"'{device}' doesn't match folder '{path.parent.name}'")
    channel = doc.get("channel")
    if channel not in CHANNELS:
        err("channel", f"must be one of {sorted(CHANNELS)}")
    elif channel != path.stem:
        err("channel", f"'{channel}' doesn't match file name '{path.name}'")
    if not is_date(doc.get("updatedAt")):
        err("updatedAt", "required, YYYY-MM-DD")

    releases = doc.get("releases")
    if not isinstance(releases, list) or not releases:
        err("releases", "must be a non-empty list")
        return errors

    seen = set()
    previous = None
    for i, release in enumerate(releases):
        where = f"releases[{i}]"
        if not isinstance(release, dict):
            err(where, "must be an object")
            continue
        version = release.get("version")
        if not (isinstance(version, str) and VERSION.match(version)):
            err(where, f"version '{version}' must look like 1.0.18-alpha.10.12 (no firmware build suffix)")
            continue
        where = f"releases[{i}] ({version})"
        if version in seen:
            err(where, "duplicate version")
        seen.add(version)
        if previous is not None and version_key(version) >= version_key(previous) and not internal_twin(version, previous):
            err(where, f"must be older than the release above it ({previous}); keep newest first")
        previous = version
        if not is_date(release.get("date")):
            err(where, "date required, YYYY-MM-DD")
        if "title" in release and not non_empty_string(release["title"]):
            err(where, "title, when present, must be a non-empty string")
        sections = release.get("sections")
        if not isinstance(sections, list) or not sections:
            err(where, "sections must be a non-empty list")
            continue
        types = set()
        for j, section in enumerate(sections):
            swhere = f"{where} sections[{j}]"
            if not isinstance(section, dict):
                err(swhere, "must be an object")
                continue
            stype = section.get("type")
            if not (isinstance(stype, str) and SECTION_TYPE.match(stype)):
                err(swhere, "type required, lowercase identifier")
            elif stype in types:
                err(swhere, f"type '{stype}' appears twice; merge the items")
            types.add(stype)
            if not non_empty_string(section.get("title")):
                err(swhere, "title required")
            items = section.get("items")
            if not isinstance(items, list) or not items:
                err(swhere, "items must be a non-empty list; drop empty sections")
            elif not all(non_empty_string(item) for item in items):
                err(swhere, "every item must be a non-empty string")
            if "media" in section:
                check_media(section["media"], items, swhere, err)
        if "features" in release:
            check_features(release["features"], sections, where, err)
            title = release.get("title")
            if isinstance(title, str) and len(title.strip()) > MAX_FEATURED_TITLE:
                err(where, f"title is {len(title.strip())} characters; with features it is the window's heading, keep it to {MAX_FEATURED_TITLE}")
    return errors


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def check_media(media, items, where, err):
    if not isinstance(media, list) or not media:
        err(where, "media, when present, must be a non-empty list")
        return
    if len(media) > MAX_MEDIA:
        err(where, f"media has {len(media)} entries; the app shows at most {MAX_MEDIA}")
    item_count = len(items) if isinstance(items, list) else 0
    for k, entry in enumerate(media):
        mwhere = f"{where} media[{k}]"
        if not isinstance(entry, dict):
            err(mwhere, "must be an object")
            continue
        unknown = set(entry) - MEDIA_FIELDS
        if unknown:
            err(mwhere, f"unknown field(s) {sorted(unknown)}")
        url = entry.get("url")
        if not (isinstance(url, str) and MEDIA_URL.match(url)):
            err(mwhere, "url required: https://… or a path in this repo such as media/10.35/name.webp")
        elif not url.startswith("https://"):
            local = (ROOT / url).resolve()
            if ROOT not in local.parents:
                err(mwhere, f"url '{url}' points outside this repo")
            elif not local.is_file():
                err(mwhere, f"url '{url}' is not a file in this repo")
            elif local.stat().st_size > MAX_MEDIA_BYTES:
                err(mwhere, f"'{url}' is over 8 MB; the app won't download it")
            elif local.suffix.lower() == ".webp":
                info = webp_info(local)
                if info is None:
                    err(mwhere, f"'{url}' is not a WebP file the validator can read (not WebP, cut short, or its header gives the wrong length)")
                else:
                    # An animated WebP (it has a loop count or frames) over the size the app plays as it is.
                    canvas, loop_count, frames = info
                    if (loop_count is not None or frames) and canvas is not None and max(canvas) > MAX_ANIMATION_SIDE:
                        err(mwhere, f"'{url}' is an animation of {canvas[0]} x {canvas[1]}; keep an animation to {MAX_ANIMATION_SIDE} px each way")
        if "type" in entry and entry["type"] not in MEDIA_TYPES:
            err(mwhere, f"type must be one of {sorted(MEDIA_TYPES)}")
        if "alt" in entry and not non_empty_string(entry["alt"]):
            err(mwhere, "alt, when present, must be a non-empty string")
        if "after_item" in entry:
            after = entry["after_item"]
            if not (is_int(after) and 0 <= after):
                err(mwhere, "after_item must be a whole number from 0")
            elif after >= item_count:
                err(mwhere, f"after_item {after} is past the last item ({item_count - 1}); leave it out to place the picture last")
        if ("width" in entry) != ("height" in entry):
            err(mwhere, "give width and height together, or neither")
        for dim in ("width", "height"):
            if dim in entry and not (is_int(entry[dim]) and entry[dim] > 0):
                err(mwhere, f"{dim} must be a whole number of pixels")


def check_features(features, sections, where, err):
    if not isinstance(features, list) or not features:
        err(where, "features, when present, must be a non-empty list")
        return
    if len(features) > MAX_FEATURES:
        err(where, f"features has {len(features)} entries; the app shows at most {MAX_FEATURES} cards")
    lines = [
        item.strip()
        for section in sections if isinstance(section, dict)
        for item in (section.get("items") if isinstance(section.get("items"), list) else [])
        if isinstance(item, str)
    ]
    covered = {}
    total_bytes = 0
    for k, feature in enumerate(features):
        fwhere = f"{where} features[{k}]"
        if not isinstance(feature, dict):
            err(fwhere, "must be an object")
            continue
        unknown = set(feature) - FEATURE_FIELDS
        if unknown:
            err(fwhere, f"unknown field(s) {sorted(unknown)}")
        for field, limit, needed in (("title", MAX_FEATURE_TITLE, True), ("text", MAX_FEATURE_TEXT, True), ("more", MAX_FEATURE_MORE, False)):
            if field not in feature and not needed:
                continue
            value = feature.get(field)
            if not non_empty_string(value):
                err(fwhere, f"{field} {'required' if needed else 'must be a non-empty string when present'}")
            elif len(value.strip()) > limit:
                err(fwhere, f"{field} is {len(value.strip())} characters; keep it to {limit} or fewer")
        covers = feature.get("covers")
        if not non_empty_string(covers):
            err(fwhere, "covers required: the exact text of the line in sections this card stands for")
        else:
            count = lines.count(covers.strip())
            if count == 0:
                err(fwhere, "covers matches no line in this release's sections; copy the line exactly")
            elif count > 1:
                err(fwhere, "covers matches more than one line in this release's sections")
            if covers.strip() in covered:
                err(fwhere, f"covers the same line as features[{covered[covers.strip()]}]")
            covered.setdefault(covers.strip(), k)
        if "media" in feature:
            total_bytes += check_feature_media(feature["media"], f"{fwhere} media", err)
    if total_bytes > MAX_FEATURE_MEDIA_BYTES_PER_RELEASE:
        err(where, f"feature pictures add up to {total_bytes} bytes; keep a release's cards under 4 MB")


def check_feature_media(entry, mwhere, err):
    """One picture for a card. Returns its size in bytes when it is a file in this repo, else 0."""
    if not isinstance(entry, dict):
        err(mwhere, "must be an object (one picture, not a list)")
        return 0
    unknown = set(entry) - FEATURE_MEDIA_FIELDS
    if unknown:
        err(mwhere, f"unknown field(s) {sorted(unknown)} (after_item is for section pictures only)")
    if "type" in entry and entry["type"] not in MEDIA_TYPES:
        err(mwhere, f"type must be one of {sorted(MEDIA_TYPES)}")
    if "alt" in entry and not non_empty_string(entry["alt"]):
        err(mwhere, "alt, when present, must be a non-empty string")
    if "invert_in_dark" in entry and not isinstance(entry["invert_in_dark"], bool):
        err(mwhere, "invert_in_dark must be true or false")
    width, height = entry.get("width"), entry.get("height")
    sized = is_int(width) and is_int(height) and width > 0 and height > 0
    if not sized:
        err(mwhere, "width and height required, whole numbers of pixels")
    elif width != height:
        err(mwhere, f"a card's picture is square; this one is {width} x {height}")
    elif width > MAX_ANIMATION_SIDE:
        err(mwhere, f"a card's picture is {MAX_ANIMATION_SIDE} px or smaller each way (800 is the size to make); this one is {width} x {height}")
    url = entry.get("url")
    if not (isinstance(url, str) and MEDIA_URL.match(url)):
        err(mwhere, "url required: https://… or a path in this repo such as media/10.35/name.webp")
        return 0
    if url.startswith("https://"):
        return 0
    local = (ROOT / url).resolve()
    if ROOT not in local.parents:
        err(mwhere, f"url '{url}' points outside this repo")
        return 0
    if not local.is_file():
        err(mwhere, f"url '{url}' is not a file in this repo")
        return 0
    size = local.stat().st_size
    if size > MAX_FEATURE_MEDIA_BYTES:
        err(mwhere, f"'{url}' is {size} bytes; keep a card's picture to 1 MB or less")
    if local.suffix.lower() == ".webp":
        info = webp_info(local)
        if info is None:
            err(mwhere, f"'{url}' is not a WebP file the validator can read (not WebP, cut short, or its header gives the wrong length)")
        else:
            canvas, loop_count, frames = info
            if sized and canvas is not None and canvas != (width, height):
                err(mwhere, f"'{url}' is {canvas[0]} x {canvas[1]}, not the {width} x {height} the entry says")
            if loop_count not in (None, 0):
                err(mwhere, f"'{url}' is saved to play {loop_count} time(s); save it to loop forever (loop count 0)")
            if frames and loop_count is None:
                err(mwhere, f"'{url}' has frames but no loop count (no ANIM chunk); save it as an animation that loops forever")
            if loop_count is not None or frames:
                check_feature_loop(frames, url, mwhere, err)
    return size


def check_feature_loop(frames, url, mwhere, err):
    """The timing of a card's animation. frames is how long each stored frame stays up, in ms."""
    if not frames:
        err(mwhere, f"'{url}' is saved as an animation but has no frames")
        return
    if len(frames) > MAX_FEATURE_FRAMES:
        err(mwhere, f"'{url}' has {len(frames)} frames; keep a card's loop to {MAX_FEATURE_FRAMES} or fewer")
    total = sum(frames)
    if not MIN_FEATURE_LOOP_MS <= total <= MAX_FEATURE_LOOP_MS:
        err(mwhere, f"'{url}' plays for {total / 1000:g} s; keep a card's loop between {MIN_FEATURE_LOOP_MS // 1000} and {MAX_FEATURE_LOOP_MS // 1000} seconds")
    short = [n for n, ms in enumerate(frames, 1) if ms < MIN_FEATURE_FRAME_MS]
    if short:
        err(mwhere, f"'{url}' has {len(short)} frame(s) shorter than {MIN_FEATURE_FRAME_MS} ms (the first is frame {short[0]} of {len(frames)}, {frames[short[0] - 1]} ms); keep every frame {MIN_FEATURE_FRAME_MS} ms or longer, which is {1000 // MIN_FEATURE_FRAME_MS} frames a second at most")


def webp_info(path):
    """What the file's chunks say about a WebP file; None if it isn't one, it is cut short, or
    its header gives another length than the file has (a reader stops where the header says).

    Returns (canvas, loop count, frames): canvas is (width, height), or None when the file has
    no VP8X chunk; loop count is None for a still; frames lists how long each stored frame of an
    animation stays up, in ms, one entry per ANMF chunk and in file order (empty for a still).
    """
    data = path.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    # The RIFF header says where the file's chunks end. A length that is too short would hide
    # every chunk after it from the checks here, so only the file's real length is taken.
    end = 8 + struct.unpack("<I", data[4:8])[0]
    if end != len(data):
        return None
    canvas = loop_count = None
    frames = []
    offset = 12
    while offset + 8 <= end:
        tag = data[offset:offset + 4]
        size = struct.unpack("<I", data[offset + 4:offset + 8])[0]
        if offset + 8 + size > end:
            return None
        body = data[offset + 8:offset + 8 + size]
        if tag == b"VP8X" and len(body) >= 10:
            canvas = (int.from_bytes(body[4:7], "little") + 1, int.from_bytes(body[7:10], "little") + 1)
        elif tag == b"ANIM" and len(body) >= 6:
            loop_count = struct.unpack("<H", body[4:6])[0]
        elif tag == b"ANMF":
            # 16 bytes before the frame's picture: x, y, width, height, then how long it stays up.
            if len(body) < 16:
                return None
            frames.append(int.from_bytes(body[12:15], "little"))
        offset += 8 + size + (size & 1)
    return canvas, loop_count, frames


def main(argv):
    # ui-<channel>.json files hold words for the app (strings), not release notes: they are not checked here
    paths = [pathlib.Path(a).resolve() for a in argv] or sorted(p for p in ROOT.glob("v1/*/*.json") if not p.name.startswith("ui-"))
    if not paths:
        print("no release notes files found under v1/", file=sys.stderr)
        return 1
    errors = [e for p in paths for e in check(p)]
    for e in errors:
        print(e, file=sys.stderr)
    if errors:
        return 1
    print(f"OK: {len(paths)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
