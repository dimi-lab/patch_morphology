# Patch morphology scoring app

A single-file HTML app for scoring images (checklist of findings plus a confidence rating). It runs offline in any modern browser, and nothing is uploaded. Results save as a CSV.

## Quick start
1. Pick how you'll distribute it: **Option 1** (send `viewer.html`, raters load their own images) or **Option 2** (build one HTML with your images embedded).
2. Send the HTML file to the raters. They double-click it to open it in a browser. No install is needed.
3. Each rater scores every image and clicks **Save results file**, then sends you the CSV (see "Using the app" below).
4. Combine the CSVs, one per rater. They share the same columns and each row has a `rater` column, so they stack directly.

**Before you share, check two things.** The built-in findings checklist is for ovarian tumor morphology, so for any other study supply your own (see "Rubric JSON"). And the images are not protected: anything embedded in or loaded into the app can be recovered from it, so only share de-identified images with people entitled to see them.

**Which option?** Option 1 is simplest to send (a small file, no Python for anyone) but each rater has to be given the image folder separately. Option 2 produces one file with the images inside, which is the easiest for raters but a large file (see its notes).

## Using the app (for raters)
1. **Open** the HTML file in a modern browser (tested in Chromium; Chrome or Edge are the safest choice). If it is `viewer.html`, choose the patch folder first (and the optional context folder and rubric file). The **Start review** button stays disabled until images are loaded.
2. **Enter your initials** and click **Start review**.
3. For each image, **tick every finding that applies**, then **rate your confidence**. An image counts as done once it has at least one finding and a confidence rating. Add an optional note in the box at the bottom.
4. Move with **Next** and **Back**, or the left and right arrow keys. Nothing advances on its own. **Next unfinished** (`u`) jumps to the next image you haven't completed.
5. **Zoom** (`z` or click the image) shows the image at 2x, and you can drag to pan. If context images were provided, the box in the overview marks the image you are scoring. Score the boxed field, not the surroundings.
6. **Save results file** downloads `results_<initials>.csv`, and the button turns highlighted once every image is done. If some are unfinished you are asked to confirm. Send that file back to whoever asked you to review.

Notes:
- **Stopping and resuming:** answers autosave in your browser as you go. To resume, open the same file in the same browser, enter the same initials, and continue. With `viewer.html`, choose the same folder again. Saved answers are tied to the image list, so a different folder starts fresh.
- **Clearing browser data** or using a different browser or profile loses the autosave, so click **Save results file** before you finish a session.
- **Time on image** is recorded in the CSV and pauses while the tab is hidden or the window is not focused.
- **No keyboard shortcut records an answer**, so a stray keypress can't score an image.

## Preparing your images
Put the patches in one folder, and the optional context images in a second folder.

```
my_patches/            my_context/
  patch_001.jpg          patch_001.jpg
  patch_002.jpg          patch_002.png     <- extension may differ
  patch_003.jpg          patch_003.jpg
```
- **A context image belongs to the patch with the same filename, ignoring the extension.** `patch_001.jpg` pairs with `patch_001.jpg` or `patch_001.png`. The match is case-sensitive, so `Patch_001` does not match `patch_001`.
- **Every patch needs a context image, or none do.** If any patch has no match, context is switched off for the whole study (the app and `build_study.py` both say so) and the patch is shown full width. Extra files in the context folder are ignored.
- **Filenames must be unique** once the extension is removed. `a.jpg` and `a.png` in the patch folder is an error.
- **The filename is shown to the rater and written to the CSV as `patch_id`**, so use neutral names (`patch_001`) and don't put a slide ID, diagnosis or group in them. Images are ordered naturally (`patch_2` before `patch_10`) unless you shuffle.
- `extract_patches.py` produces this layout automatically (`patches/<patch_id>.jpg` and `context/<patch_id>.jpg`).

## Option 1: raters load their own images (no Python)
Send `viewer.html` plus the image folder (and your rubric file, if it isn't the default). The rater opens it, picks a folder of images (and optionally a folder of context images with matching filenames, and a rubric `.json`), enters initials and starts. Supported: jpg, png, webp, gif, bmp. TIFF is not displayable in browsers, so use Option 2 for TIFF, which converts it.

- The browser may ask to confirm that you want to "upload" the folder. Nothing is uploaded; the images are only read in the page.
- `viewer.html` ships with the default (ovarian) findings. Either have raters pick your rubric `.json` on the start screen, or bake yours in: `python build_study.py --viewer --rubric my_rubric.json --out viewer.html`.
- The start screen has an optional **Shuffle order** box with a seed. Give every rater the same setting if you want them to see the same order.

## Option 2: package a fixed set
Needs Python 3. Keep `build_study.py`, `app_template.html` and `rubric.default.json` in the same folder, because the builder reads the other two from next to itself.
```
pip install pillow          # only needed for --max_side or non-JPEG input
python build_study.py --patches my_patches --out study.html
python build_study.py --patches my_patches --context my_context --rubric my_rubric.json \
    --shuffle-seed 7 --max_side 1024 --out study.html
```
The images are embedded, so `study.html` is the only file to send. The rubric is embedded too, so raters don't need to load anything. The HTML is about a third larger than the images it contains, so a few hundred full-size patches can reach tens of MB; the builder warns above 25 MB, and `--max_side 1024` shrinks it. `--quality` (default 85) sets the JPEG quality when images are re-encoded, which happens with `--max_side` or for non-JPEG input. Files are ordered naturally by name unless you pass `--shuffle-seed`, which gives one fixed shuffled order for every rater.

`--viewer` instead of `--patches` rebuilds `viewer.html` with no images.

## Optional: cut patches out of whole-slide images
If your patches are coordinates on slides rather than image files, `extract_patches.py` writes the patch and context images for you. Skip this if you already have image files.
```
pip install pandas pillow openslide-python     # plus the OpenSlide library
python extract_patches.py --manifest manifest.csv --slide_dir /path/to/slides --out_dir my_study
python build_study.py --patches my_study/patches --context my_study/context
```
`manifest.csv` needs `patch_id, slide_id, x, y, w, h` (level-0 pixels, top-left corner), with `slide_id` being the slide filename without its extension. See `manifest.example.csv`; its slide ids are placeholders. Use `--slide_ext` if your slides are not `.svs`. `--context_factor` (default 8) sets how many patch-widths the context view spans, and `--context_level` the pyramid level it is read from. Every patch is resized to one common size (`--patch_px`) so image dimensions can't identify a slide. The context image is a wider, lower-magnification view with the field outlined in cyan.

## Rubric JSON
```json
{
  "title": "My study",
  "field_um": 360,
  "instructions": ["Optional list of start-screen steps; omit for the default."],
  "findings":   [{"key": "solid", "text": "Solid architecture"}],
  "confidence": [{"value": 1, "anchor": "guessing"}, {"value": 2, "anchor": ""}, {"value": 3, "anchor": "certain"}]
}
```
`key` is letters, digits or underscores and must be unique. `num` (optional) is the on-screen number. `text` is what the rater sees. `confidence` is a list of numeric `value`s, and an `anchor` is a short label shown on hover and in the instructions (use `""` for none). `title`, `field_um` (shown on the start screen as the field width in µm) and `instructions` are optional. `rubric.default.json` is the ovarian morphology rubric from the original study and is what you get if you supply none. Findings are always "tick all that apply"; there is no single-choice mode.

## Results CSV
One row per image: `rater, patch_id, confidence, n_findings, findings, f_<key>…, note, seconds_on_patch, first_answered_utc, last_answered_utc`. The patch id is the image filename without its extension, so name files neutrally. `rater` is the initials the rater typed (8 characters at most), which also name the download, `results_<initials>.csv`, so give each rater distinct initials. `confidence` is blank and `findings` empty for an image that was skipped. `f_<key>` is 1 if that finding was ticked, else 0, and `findings` is the same list joined by `;`. `seconds_on_patch` is the time spent on that image.

Autosave is keyed by the rater's initials, the rubric title and the exact image list in its order, so changing the folder, the rubric title or the shuffle setting starts a fresh session.
