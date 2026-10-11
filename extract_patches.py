"""
Cut patches and context views out of whole-slide images (optional step).

Only needed if your patches are not already image files. If you have a folder of
patch images, skip this and pass it straight to build_study.py or viewer.html.

For each row of the manifest CSV this writes two JPEGs:

  patches/<patch_id>.jpg   the field itself, read at level 0 and resized to one
                           common pixel size
  context/<patch_id>.jpg   a low-magnification view around the same field with
                           the field outlined, for architectural context

manifest.csv needs these columns (see manifest.example.csv):

  patch_id   unique name; becomes the filename and is shown to the rater
  slide_id   slide filename without its extension, found in --slide_dir
  x, y       top-left corner of the field in level-0 pixels
  w, h       field size in level-0 pixels

Extra columns are ignored. Neither the slide_id nor any other column reaches the
output images, which carry only the patch_id.

Patches are resized to a single common size. If fields come from slides with
different pixel sizes their native extent varies, and leaving it in place would
make image dimensions a slide fingerprint, which breaks blinding.

Requires pandas, Pillow and openslide-python.

Example
-------
python extract_patches.py \
    --manifest manifest.csv \
    --slide_dir /path/to/slides \
    --out_dir my_study \
    --patch_px 1024 \
    --context_px 768
python build_study.py --patches my_study/patches --context my_study/context
"""

import argparse
import sys
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw

try:
    import openslide
except ImportError:  # pragma: no cover
    sys.exit(
        "openslide is required: pip install openslide-python (and the OpenSlide "
        "library, e.g. conda install -c conda-forge openslide)."
    )

# Outline colour for the patch footprint on the context view. Cyan reads clearly
# against H&E pink/purple without being mistaken for stain.
OUTLINE_RGB = (0, 190, 255)


# -------------------- Image helpers --------------------
def read_region_rgb(slide, location, level, size) -> Image.Image:
    """
    read_region as RGB with anything outside the slide painted white.

    openslide does not handle out-of-bounds requests uniformly: depending on the
    slide and backend the overhang comes back either transparent or as opaque
    black, so compositing on alpha alone is not enough. A black band matters here
    beyond looking wrong -- it can be mistaken for dark staining or artifact, so
    it would prime raters toward a finding. Clip the request to the slide and paint the remainder white.
    """
    downsample = slide.level_downsamples[level]
    slide_w, slide_h = slide.dimensions  # level 0

    canvas = Image.new("RGB", size, (255, 255, 255))

    # Requested window in level-0 coordinates, clipped to the slide.
    x0 = max(int(location[0]), 0)
    y0 = max(int(location[1]), 0)
    x1 = min(int(location[0]) + int(round(size[0] * downsample)), slide_w)
    y1 = min(int(location[1]) + int(round(size[1] * downsample)), slide_h)
    if x1 <= x0 or y1 <= y0:
        return canvas  # window misses the slide entirely

    sub_size = (
        max(1, int(round((x1 - x0) / downsample))),
        max(1, int(round((y1 - y0) / downsample))),
    )
    region = slide.read_region((x0, y0), level, sub_size)
    tissue = Image.new("RGB", region.size, (255, 255, 255))
    tissue.paste(region, mask=region.split()[3])

    canvas.paste(
        tissue,
        (
            int(round((x0 - int(location[0])) / downsample)),
            int(round((y0 - int(location[1])) / downsample)),
        ),
    )
    return canvas


def extract_patch(slide, row, patch_px: int) -> Image.Image:
    """The field at level 0, normalised to patch_px square."""
    img = read_region_rgb(slide, (int(row.x), int(row.y)), 0, (int(row.w), int(row.h)))
    return img.resize((patch_px, patch_px), Image.LANCZOS)


def extract_context(slide, row, context_px: int, context_factor: float,
                    context_level: int) -> Image.Image:
    """
    A wider field around the patch, read at context_level, patch outlined.

    The requested region is deliberately not clamped to the slide bounds: an
    off-edge request flattens to white and keeps the patch rectangle in the
    correct place, whereas clamping would shift the whole frame and put the
    outline over the wrong tissue.
    """
    downsample = slide.level_downsamples[context_level]

    span = int(round(row.w * context_factor))
    loc_x = int(round(row.x + row.w / 2 - span / 2))
    loc_y = int(round(row.y + row.h / 2 - span / 2))
    side = max(1, int(round(span / downsample)))
    size = (side, side)

    img = read_region_rgb(slide, (loc_x, loc_y), context_level, size)

    # Patch footprint in this region's pixel space.
    scale = context_px / img.size[0]
    img = img.resize((context_px, context_px), Image.LANCZOS)

    x0 = ((row.x - loc_x) / downsample) * scale
    y0 = ((row.y - loc_y) / downsample) * scale
    x1 = x0 + (row.w / downsample) * scale
    y1 = y0 + (row.h / downsample) * scale

    width = max(2, round(context_px / 200))
    ImageDraw.Draw(img).rectangle([x0, y0, x1, y1], outline=OUTLINE_RGB, width=width)
    return img


# -------------------- Driver --------------------
def check_slides_present(manifest: pd.DataFrame, slide_dir: Path, ext: str) -> None:
    """Fail before doing any work if any slide is missing."""
    missing = sorted(
        {sid for sid in manifest["slide_id"].unique() if not (slide_dir / f"{sid}{ext}").is_file()}
    )
    if missing:
        raise FileNotFoundError(
            f"{len(missing)} slide(s) in the manifest are absent from {slide_dir}: "
            f"{missing[:5]}{' ...' if len(missing) > 5 else ''}. "
            f"Silently skipping them would drop patches, so this is fatal. "
            f"Fetch the slides or remove those rows from the manifest."
        )


def extract_all(manifest: pd.DataFrame, slide_dir: Path, out_dir: Path, args) -> None:
    patch_dir = out_dir / "patches"
    context_dir = out_dir / "context"
    patch_dir.mkdir(parents=True, exist_ok=True)
    context_dir.mkdir(parents=True, exist_ok=True)

    total_bytes = 0

    # Group by slide so each WSI is opened once. Output order does not matter:
    # the app orders by patch_id (or a seeded shuffle), not by extraction order.
    for slide_id, grp in manifest.groupby("slide_id", sort=False):
        slide = openslide.OpenSlide(str(slide_dir / f"{slide_id}{args.slide_ext}"))
        context_level = min(args.context_level, slide.level_count - 1)

        for row in grp.itertuples(index=False):
            patch_path = patch_dir / f"{row.patch_id}.jpg"
            context_path = context_dir / f"{row.patch_id}.jpg"

            if args.skip_existing and patch_path.exists() and context_path.exists():
                total_bytes += patch_path.stat().st_size + context_path.stat().st_size
                continue

            extract_patch(slide, row, args.patch_px).save(
                patch_path, "JPEG", quality=args.patch_quality, optimize=True
            )
            extract_context(
                slide, row, args.context_px, args.context_factor, context_level
            ).save(context_path, "JPEG", quality=args.context_quality, optimize=True)

            total_bytes += patch_path.stat().st_size + context_path.stat().st_size

        slide.close()
        print(f"[INFO] {slide_id}: {len(grp)} patch(es)")

    n = len(manifest)
    mb = total_bytes / 1024 ** 2
    print(f"\n[INFO] Extracted {n} patches + {n} context views into {out_dir}")
    print(f"[INFO] Image payload {mb:.1f} MB; base64-embedded that is ~{mb * 4 / 3:.1f} MB of HTML")
    if mb * 4 / 3 > 45:
        print(
            "[WARN] Projected app size is large. Reduce --context_quality or "
            "--context_px first; keep patch fidelity."
        )


# -------------------- CLI --------------------
def main():
    parser = argparse.ArgumentParser(
        description="Cut sampled patches and context views out of the whole-slide images."
    )
    parser.add_argument("--manifest", required=True, help="CSV with patch_id, slide_id, x, y, w, h (see manifest.example.csv).")
    parser.add_argument("--slide_dir", required=True, help="Directory of whole-slide images.")
    parser.add_argument("--slide_ext", default=".svs",
                        help="Slide file extension, matched to slide_id (default .svs).")
    parser.add_argument("--out_dir", default=".", help="Parent for patches/ and context/.")
    parser.add_argument(
        "--patch_px",
        type=int,
        default=1024,
        help="Common square size for every patch. 1024 keeps nuclear detail "
             "while holding the embedded app to a manageable size.",
    )
    parser.add_argument(
        "--context_px",
        type=int,
        default=768,
        help="Square size for the context views. Keep this at or above the app's "
             "overview panel cap (760 px) so the panel never upscales.",
    )
    parser.add_argument(
        "--context_factor",
        type=float,
        default=8.0,
        help="Context field width as a multiple of the patch width.",
    )
    parser.add_argument(
        "--context_level",
        type=int,
        default=2,
        help="Pyramid level for the context view (a typical 40x slide has "
             "downsamples 1, 4, 16, ...). "
             "Clamped per slide to the deepest level available.",
    )
    parser.add_argument("--patch_quality", type=int, default=88, help="JPEG quality for patches.")
    parser.add_argument("--context_quality", type=int, default=78, help="JPEG quality for context.")
    parser.add_argument(
        "--skip_existing",
        action="store_true",
        help="Leave already-extracted pairs alone instead of rewriting them.",
    )
    args = parser.parse_args()

    if args.context_factor <= 1:
        parser.error("--context_factor must be greater than 1 to show any context.")

    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        print(f"[ERROR] Manifest not found: {manifest_path}.",
              file=sys.stderr)
        return 1

    manifest = pd.read_csv(manifest_path)
    need = {"patch_id", "slide_id", "x", "y", "w", "h"}
    if need - set(manifest.columns):
        print(f"[ERROR] Manifest is missing column(s): {sorted(need - set(manifest.columns))}",
              file=sys.stderr)
        return 1
    if manifest["patch_id"].duplicated().any():
        print("[ERROR] patch_id values must be unique.", file=sys.stderr)
        return 1
    slide_dir = Path(args.slide_dir)

    check_slides_present(manifest, slide_dir, args.slide_ext)
    extract_all(manifest, slide_dir, Path(args.out_dir), args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
