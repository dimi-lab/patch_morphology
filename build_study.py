"""
Build a self-contained image-scoring app from a folder of your own patches.

Writes one HTML file with every image base64-embedded. It opens by double-click,
needs no install and makes no network request, so it can be emailed or put on a
shared drive and run offline.

Only the filename stem crosses into the app, as the patch id. Name your files
with something neutral (patch_001.jpg), because the stem is shown to the rater
and written to the results file.

Examples
--------
python build_study.py --patches my_patches --out study.html
python build_study.py --patches my_patches --context my_context --rubric my_rubric.json
python build_study.py --viewer          # empty app that loads a folder in the browser
"""

import argparse
import base64
import io
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}


def load_rubric(path):
    rubric = json.loads(Path(path).read_text(encoding="utf-8"))
    err = check_rubric(rubric)
    if err:
        raise ValueError(f"{path}: {err}")
    return rubric


def check_rubric(r):
    """Mirror of checkRubric() in app_template.html. Returns an error string or None."""
    if not isinstance(r, dict):
        return "the rubric must be a JSON object"
    findings = r.get("findings")
    if not isinstance(findings, list) or not findings:
        return 'needs a non-empty "findings" list'
    seen = set()
    for i, f in enumerate(findings, 1):
        key = f.get("key") if isinstance(f, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_]+", key):
            return f'finding {i}: "key" must be letters, digits or underscores'
        if key in seen:
            return f'duplicate finding key "{key}"'
        seen.add(key)
        if not isinstance(f.get("text"), str) or not f["text"].strip():
            return f'finding "{key}" needs "text"'
        f.setdefault("num", i)
    conf = r.get("confidence")
    if not isinstance(conf, list) or not conf:
        return 'needs a non-empty "confidence" list'
    for i, c in enumerate(conf, 1):
        if not isinstance(c, dict) or isinstance(c.get("value"), bool) or not isinstance(c.get("value"), (int, float)):
            return f'confidence entry {i} needs a numeric "value"'
        if not isinstance(c.get("anchor"), str):
            c["anchor"] = ""
    if not isinstance(r.get("title"), str) or not r["title"].strip():
        r["title"] = "Morphology review"
    return None


def data_uri(path, max_side, quality):
    """JPEG data URI. Re-encodes unless the file is already a JPEG within max_side."""
    raw = path.read_bytes()
    if path.suffix.lower() in (".jpg", ".jpeg") and not max_side:
        return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")
    from PIL import Image  # only needed when re-encoding or for non-JPEG input

    im = Image.open(io.BytesIO(raw))
    if max_side and max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def list_images(folder):
    files = [p for p in Path(folder).iterdir() if p.suffix.lower() in EXTS and p.is_file()]
    stems = [p.stem for p in files]
    dup = {s for s in stems if stems.count(s) > 1}
    if dup:
        raise ValueError(f"Duplicate image names (same stem, different extension): {sorted(dup)}")
    key = lambda p: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.stem)]
    return sorted(files, key=key)


def build(patches_dir, context_dir, rubric, shuffle_seed, max_side, quality):
    payload = []
    if patches_dir:
        patches = list_images(patches_dir)
        if not patches:
            raise FileNotFoundError(f"No images found in {patches_dir}")
        ctx = {}
        if context_dir:
            ctx = {p.stem: p for p in list_images(context_dir)}
            missing = [p.stem for p in patches if p.stem not in ctx]
            if missing:
                print(f"[WARN] {len(missing)} patch(es) have no context image "
                      f"(e.g. {missing[0]}); context is turned off for the whole study.",
                      file=sys.stderr)
                ctx = {}
        if shuffle_seed is not None:
            random.Random(shuffle_seed).shuffle(patches)
        for p in patches:
            payload.append({
                "id": p.stem,
                "p": data_uri(p, max_side, quality),
                "c": data_uri(ctx[p.stem], max_side, quality) if p.stem in ctx else None,
            })

    html = (HERE / "app_template.html").read_text(encoding="utf-8")
    # "</" is escaped so no image id or rubric text can close the script element.
    dump = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("__RUBRIC_JSON__", dump(rubric))
    html = html.replace("__PATCHES_JSON__", dump(payload))
    return html, len(payload)


def main():
    ap = argparse.ArgumentParser(description="Build a single-file image scoring app.")
    ap.add_argument("--patches", help="Folder of images to score.")
    ap.add_argument("--context", help="Optional folder of context images, same filenames.")
    ap.add_argument("--rubric", default=str(HERE / "rubric.default.json"),
                    help="Findings and confidence scale as JSON. Default: rubric.default.json.")
    ap.add_argument("--out", default="study.html", help="Output HTML file.")
    ap.add_argument("--shuffle-seed", type=int, default=None,
                    help="Shuffle the order with this seed. Default: natural filename order.")
    ap.add_argument("--max_side", type=int, default=0,
                    help="Downscale images so the longer side is at most this many pixels (needs Pillow).")
    ap.add_argument("--quality", type=int, default=85, help="JPEG quality when re-encoding.")
    ap.add_argument("--viewer", action="store_true",
                    help="Build an app with no images; the rater loads a folder in the browser.")
    args = ap.parse_args()

    if not args.viewer and not args.patches:
        ap.error("give --patches DIR, or --viewer for the load-in-browser version")
    try:
        rubric = load_rubric(args.rubric)
        html, n = build(None if args.viewer else args.patches,
                        args.context, rubric, args.shuffle_seed, args.max_side, args.quality)
    except (OSError, ValueError, ImportError) as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    mb = out.stat().st_size / 1024 ** 2
    print(f"[INFO] Wrote {out}: {n} images, {len(rubric['findings'])} findings, {mb:.1f} MB")
    if mb > 25:
        print("[WARN] Over the usual email attachment limit. Share by a link, or rebuild "
              "with --max_side 1024.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
