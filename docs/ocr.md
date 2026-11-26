# Reading layer and OCR settings (CIPW-7, tuned in CIPW-25)

`src/extraction/reading.py` returns `PageWords` (words + boxes in PDF points, top-left origin) for any page:

| Page | Detected by | Read with |
| --- | --- | --- |
| Digital PDF | real text, no full-page image, clean characters | PDF text layer (`page.get_text("words")`) |
| Scan | one image covers > 60 % of the page | **our Tesseract OCR** |
| Scan with an OCR layer from the scanner software | same as scan | **our Tesseract OCR**; the existing layer is ignored |
| Digital PDF with broken encoding | < 90 % normal characters or no digits | Tesseract OCR |

Why the scanner's OCR layer is ignored: on `26161516_2025` (Adobe Paper Capture) it misread a third of the shaded totals, e.g. `46 863 840` → `46163840`, `24 967 588` → `24H7518`.

## Default OCR configuration

`OcrConfig()` in `src/extraction/ocr.py`:

1. Render at **300 DPI**.
2. **Shading removal:** if the page has coloured row shading, use the colour channel in which the shading is lightest (red for the usual pink totals). Text stays dark, shading becomes near-white.
3. **Deskew** from long horizontal lines (Hough); the angle is stored in `PageWords.skew`. Boxes are mapped back to the original page; the parser straightens them with `layout.straighten()`.
4. **Adaptive threshold** (Gaussian, block 31, C 15).
5. **Table-line removal** (morphological opening, horizontal and vertical).
6. Tesseract `lang=ces`, `--psm 6`, `preserve_interword_spaces=1`, with the Czech model shipped in `models/tessdata/` (the official `tessdata` model; see the comparison below). The page locator reads with the same model.
7. **Grey profile, second pass:** a page without coloured shading whose first reading is weak (mean confidence < 75) or which is more than 15 % mid-grey is read again with a median blur (5) and a wider, stricter adaptive window (51/25). This removes the halftone dots of grey-shaded total rows on scanned justice.cz forms. The reading with more numbers read at confidence ≥ 80 is kept, so the second pass never makes a page worse; it only costs time on weak pages.

| Grey-shaded scanned form (`27114147_2024`, p. 9), 18 numbers on shaded rows | Found |
| --- | --- |
| default (adaptive 31/15) | 5 / 18 |
| median 5 + adaptive 51/25 (grey profile) | 16 / 18 |
| median 5 + fixed threshold 140 | 18 / 18, but only 38 / 108 on the pink-shaded Mondi scan |

A fixed share-of-grey threshold to pick the profile did not work: on a sample of 22 real pages the grey profile was clearly better on 10 and clearly worse on 4 (e.g. 128 → 43 confident numbers), hence the best-of-two rule.

## Measurements on the real scan (26161516_2025, pages 20–22, 108 ground-truth numbers)

Numbers found exactly anywhere on the page (simple recall, before the parser):

| Configuration | Recall | Mean conf | Time (3 pages) |
| --- | --- | --- | --- |
| grayscale + Otsu, psm 6 (first version) | 37 / 108 | 81.9 | 26 s |
| max(R,G,B) + Otsu, psm 6 | 42 / 108 | 73.4 | 27 s |
| red channel + Otsu, psm 6 | 38 / 108 | 73.4 | 27 s |
| red channel + fixed threshold 150, psm 4 | 70 / 108 | 71.7 | 28 s |
| **red channel + adaptive, psm 6 (default)** | **69 / 108** | **81.0** | **29 s** |
| red channel + adaptive, psm 4 | 70 / 108 | 81.1 | 29 s |
| red channel + adaptive, 400 DPI | 43 / 108 | 51.9 | 55 s |
| red channel + adaptive, table lines kept | 67 / 108 | 36.8 | 31 s |

Plain rows are read almost perfectly. The remaining misses are bold digits on shaded total rows (`24 967 588` → `24067 508`). They are caught by the accounting checks (CIPW-10) and re-read with other settings (CIPW-11).

## Comparison of settings through the whole pipeline (CIPW-25)

`python scripts/ocr_grid.py --scans` reads the statement pages of every scanned, complete ground truth file with one setting, parses them, runs the checks and the re-read of doubted cells (as the pipeline does) and scores the values against the ground truth. Each setting changes one thing from the default, so its effect is clear. The settings were first compared on the four hardest scans (Mondi with shaded totals, `26915758` with a stamp over the liabilities, `28297580`, `28437098`), then the most promising ones on all nine scans.

All 9 scanned ground truth files, 870 values (22 Oct 2026, on a developer's computer; the image's numbers are in *Versions* below):

| Setting | Values correct | Wrong, not flagged | Not found | s / page* |
| --- | --- | --- | --- | --- |
| **default: 300 DPI, adaptive threshold, line removal, deskew, psm 6, tessdata model** | **96.0 %** | 3 | 21 | 10.1 |
| model `tessdata_fast` | 95.6 % | 2 | 25 | 15.6 |
| model `tessdata_best` | 95.6 % | 3 | 21 | 19.5 |
| 200 DPI | 94.3 % | 5 | 18 | 12.8 |
| no deskew | 90.9 % | 10 | 44 | 3.5 |
| psm 4 | 89.7 % | 2 | 77 | 22.6 |
| Otsu threshold | 86.2 % | 12 | 100 | 14.3 |

Only on the four hardest scans (415 values) and clearly worse there: 400 DPI (65.5 %), psm 11 (71.8 %), no binarisation (5.5 %), table lines kept (4.6 %). The fast model was the best one on these four (91.3 % against 90.6 %, 1 wrong value not flagged against 3), but not on all nine.

\* first read of each page while the files run side by side; one page at a time, without other load, on `26915758` (3 pages): standard model 17.6 s, fast 13.4 s, best 20.0 s per page.

**Decision:** the default stays as it was; the model is the official `tessdata` Czech model, now shipped in `models/tessdata/` (byte for byte the one installed with Tesseract 5.4 on Windows). Before, the Docker image and CI read with the `tessdata_fast` model of the Ubuntu/Debian package and Windows with `tessdata`, so the same PDF could be read differently (the page locator missed a page of `09704086` in CI only); now every machine reads with the same model. `models/tessdata/eng.traineddata` is used only for the digits of the re-read (CIPW-11). The folder is set once through `TESSDATA_PREFIX` (`ocr.tessdata` in `config/fides.yaml`), which also works with a path that contains spaces.

What helped more than any OCR setting on the hard scans were three parser rules found during the comparison (`docs/parser.md`): the balance-sheet side told by its rows when PASIVA is not readable, a ruling after a number read as a bracket (`0)`), and row numbers read with the shift of the lines around them (a stamp over the first rows of the liabilities, a form version numbering its rows differently). `26915758` went from 53.6 % to 76.8 %, `28297580` from 87.0 % to 92.2 %.

## Speed (CIPW-50)

Almost all the time of a scan goes to Tesseract. Two changes, both with exactly the same output as before (the same pages, words and values on every file checked):

1. **Pages side by side** (`src/extraction/parallel.py`): the page locator, the `read` stage and the re-read of doubted cells (CIPW-11) run Tesseract on several pages or cells at once. Threads are enough, because Tesseract runs as its own process; PyMuPDF is called under a lock, as it must not be used by two threads at once. Results keep the page order. On this PC (i5-8600K, 6 cores) 6 workers with 1 Tesseract thread each read the 6 statement pages of `27114147_2024` in 49.9 s; 3 workers × 2 threads 53.1 s, 2 workers 57.5 s, one page at a time 84.6 s.
2. **Light page locator with the full one as the fallback** (`src/extraction/locate.py`): on a PDF with at least 10 scanned pages, the locator first OCRs only the top third of every page (titles, the column header, AKTIVA CELKEM). As soon as a top shows a statement, the whole page and its neighbours are read (while the other tops are still being read), then the pages next to what was found until the statements are complete. If the result is incomplete (no balance sheet, a balance sheet without its assets or liabilities, an income statement title not followed), the remaining pages are read whole and located again: that is the full locator as before, it decides whenever the light one is not sure. The stage note says which one decided ("light (9 of 37 scanned pages read whole)", "full (balance sheet without its assets after the light pass)").

**Pipeline times** (`python -m src.pipeline … --skip-report`, offline):

| PDF | before | now |
| --- | --- | --- |
| `27114147_2024`, scan without text layer, 37 pages | 193.7 s (locate 67.7, read 97.8, re-read 27.5) | **70.7 s** (locate 15.5, read 48.6, re-read 5.8) |
| `26161516_2025`, scan with the scanner's text layer, 38 pages | 53.6 s | **24.6 s** |

**Light vs full locator** on the 42 index PDFs with scanned pages: the same pages on all 42; the light one decided on 20, fell back 3 times, the other 19 have fewer than 10 scanned pages and are read whole at once. Index accuracy unchanged (67 of 68, the known Shoptet failure). On 6 cores both take about the same time in total (665 s vs 678 s): the light one wins on long PDFs (`60193336_2025`, 194 pages: 65 s vs 110 s) and loses a few seconds on mid-size scans and on a fallback. It reads 35 % less (the top third instead of whole pages), so it gains more on a machine with fewer cores, such as a small server running the Docker image.

Settings (`config/fides.yaml`, `performance`): `ocr_workers` (0 = one per CPU core), `tesseract_threads` (1), `light_locator` (true). `scripts/run_reading.py` runs files in parallel processes and reads the pages of each one at a time.

## Versions: the Docker image is the reference (CIPW-64)

The same scan is read a little differently by another version of Tesseract. **Cofidis runs the image, so only the image's numbers are quoted** (report, presentation, CIPW-19). Today, on the ground truth (15 files, 1 379 values, 24 Nov 2026): **96.2 % correct, 1 wrong and not flagged (silent error), 13 wrong but flagged for review, 39 not found.**

How it got there (the same ground truth, each time in the image, the last column on a developer's computer with Tesseract 5.4.0 for Windows):

| | Tesseract 5.5.0, parser before | 5.5.0, parser now | **5.5.4, parser now** | developer's computer before |
| --- | --- | --- | --- | --- |
| values correct | 95.1 % | 95.7 % | **96.2 %** | 96.1 % |
| silent errors | 4 | 1 | **1** | 3 |
| wrong but flagged | 12 | 11 | **13** | 12 |
| not found | 51 | 47 | **39** | 39 |

**What makes the difference is the version of Tesseract** (measured in the image, with nothing else changed):
- Tesseract 5.5.0 built from its source gave the same counts for every file as Debian's package, so the compiler is not the reason; 5.5.4 built the same way gave 95.9 % with the parser of that day.
- 5.3.0 (Debian 12) gave 86.9 %: it read the pages it found like 5.5.0, but the page locator missed two statements. 5.4.0 from its source crashed in the image and was not measured.
- The libraries are not the reason: OpenCV 5.0.0.93, PyMuPDF 2.0, and both with Pillow 12.3.0 gave the same counts for every file as the image's own versions.

Many of the values that are not found are printed zeros (all 6 that 5.5.0 missed on `47114983_2024`).

**5.5.4 or Debian's 5.5.0?** On the 48 scans without ground truth, where nothing was tuned, the two are about equal (same parser):

| 48 scans without ground truth | 5.5.0 | 5.5.4 |
| --- | --- | --- |
| values read | 5 439 | 5 434 |
| values to review | 1 128 | 1 086 |
| accounting checks failed | 309 of 1 998 | 298 of 1 999 |
| models with a score | 59 | 55 |

The four scores 5.5.4 does not give are two companies whose inputs fail the checks (one had IN05 23.3 and Altman Z′ 73.1, which is not a real score). 5.5.4 is better on the ground truth and fixes the 14 CVEs the Debian tracker lists as open for 5.5.0 (24 Nov 2026). By their titles most need a manipulated model file, and Fides uses its own models, so this was not urgent.

Four CI runs on different processors (AMD EPYC 7763 and 9V74, Intel Xeon 6973P-C) gave identical counts for every file with the same versions (5.5.0).

**What is fixed**

| Part | Where | Today |
| --- | --- | --- |
| Debian, Python | `Dockerfile`: `FROM python:…@sha256:…` | Debian 13 (trixie), Python 3.12.16 |
| Tesseract | `Dockerfile`: the release and its commit (`TESSERACT_VERSION`, `TESSERACT_COMMIT`), built from source | 5.5.4 |
| Leptonica | `Dockerfile`: `libleptonica6=…`, `libleptonica-dev=…` | 1.84.1-4 |
| OCR models | `models/tessdata` in Git | official `tessdata` (ces, eng) |
| Python packages, also the ones the others need | `requirements.lock` (`==`) | 60 packages |
| Web app | `Dockerfile`: `FROM node:…@sha256:…`, `web/package-lock.json` | Node 22.23.5 |

`tests/test_image_versions.py` refuses a package without a version, and CI compares the packages in the image with the lock. Not fixed: the other Debian libraries that are installed with them (`libgl1`, `libglib2.0-0`, image decoders such as libpng); they hand the pixels of a page over without loss, so they should not change a reading.

`requirements.txt` stays the list of what Fides needs, with minimum versions. A package added there must also be added to `requirements.lock` (the test says so).

**Measure in the image**

- **In CI:** every push measures the ground truth in the image (`docker.yml`, *Extraction accuracy in the image*). The table is a notice on the run's page, the details are in the artifact `image-evaluation` (`evaluation.json`: every value that is not right). Below 96 % or above 1 silent error the run fails and nothing is published; raise the thresholds when the extraction gets better.
- **On your computer with Docker** (`docs/run.md`):

  ```bash
  docker compose build
  docker compose run --rm fides python scripts/evaluate_extraction.py --json outputs/evaluation.json
  ```

- **In the dev container** (VS Code, *Reopen in Container*): it is built from the same `Dockerfile`, so `python scripts/evaluate_extraction.py` reads with the same versions.

The cache of read pages (`outputs/cache/pagewords`) belongs to the versions that read them, so results of two machines never mix. The first line of the output names the versions.

**Change a version on purpose**

1. On a branch, change the version where it is fixed:
   - *Base image:* `docker buildx imagetools inspect python:3.12-slim-trixie` prints the current digest; put it and the full version (`3.12.16-slim-trixie`) into `FROM`.
   - *Tesseract:* a release on [GitHub](https://github.com/tesseract-ocr/tesseract/releases) and its commit: `git ls-remote --tags https://github.com/tesseract-ocr/tesseract "5.5.4^{}"`.
   - *Leptonica:* the version on [packages.debian.org](https://packages.debian.org/trixie/libleptonica6), the same for both packages. When Debian replaces a fixed version, the build stops with "Version … was not found".
   - *One Python package:* its line in `requirements.lock`.
   - *All Python packages:* `docker run --rm -v "$PWD:/w" -w /w python:3.12.16-slim-trixie sh -c "pip install -q -r requirements.txt && python scripts/versions.py --freeze"` prints the new list. Without Docker: let the `Dockerfile` install `requirements.txt` for one push; the run stops at the comparison and its notice *Python packages in the image* is the new list.
2. Push. CI measures the accuracy with the new versions.
3. Compare with the table above. Merge when it is not worse, and write the numbers here and in `docs/decisions.md`.

Fixed versions get no security updates by themselves: check the base image and the packages at the latest before each release (`docs/production.md`).

## Batch run on all statements (`scripts/run_reading.py`)

```bash
python scripts/run_reading.py            # every PDF in data/raw/, 5 worker processes
python scripts/run_reading.py --index    # only data/index.csv
```

Locates the statement pages, reads them, writes `outputs/ocr/{file}_p{page}.json`, a debug PNG per page and `outputs/ocr/summary.csv` (source, page kind, fallback, words, mean confidence, share of words below 60, skew, seconds per page). Results of the run on 19 Oct 2026 are in the CIPW-7 comment.

## Debugging

```bash
python -m src.extraction.reading data/raw/26161516_2025_statement.pdf 20
```

writes `outputs/ocr/<file>_p20.json` and a PNG with every word box (green = confidence ≥ 70, red below).

## Issue

CIPW-19 – Delivery Evaluation

What changed

Added an evaluation script for all 15 ground truth files.

Added extraction accuracy and the share of values found.

Added separate results for digital and scanned documents, and full and abbreviated statements.

Added OCR confidence and validation results before and after the re-read.

Added processing time measurements.

Added offline mode for comparable pipeline times.

Added evidence exports for the failure analysis.

Improved Docker commit detection and UTF-8 compatibility.

## Testing

The previous version was successfully tested by Jakub on all 15 ground truth files. The extraction results matched the existing evaluation script.

The updated version was checked for Python syntax, line lengths and grouping calculations. A new CI and Docker test is still required.

The official Docker accuracy is 96.2%, with one silent error, 13 wrong but flagged values and 39 missing values.

All exported screenshots must be checked for personal information before being used in the presentation.
