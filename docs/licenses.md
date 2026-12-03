# Licenses (CIPW-71)

What Fides is built from, under which license, and what follows from it. The Python packages are the ones of `requirements.lock`, so exactly what the Docker image installs; the web packages are the ones built into the app. `tests/test_licenses.py` keeps the tables equal to the lock files.

This page lists facts, not legal advice. What a license means for Cofidis' use is for Cofidis' legal department to judge.

## Fides itself

The code and the documentation of this repository are the output of the IPW 2026 project for Cofidis. They carry no open-source license.

The project tutor, Pavel Mužík (CTU), answered on 3 December 2026:
- Cofidis is the client of the project and funds the IPW, so it is the final receiver of the solution and its owner afterwards. The contract does not say so explicitly.
- The code and the documentation are therefore closed source, shared only between the team and Cofidis. Any sharing outside of the two parties must be approved by Cofidis, in another contract.
- The dependencies, PyMuPDF included, only need to be listed in the documentation: this page.

Cofidis has not answered the questions about it (CIPW-51).

## What needs attention

1. **PyMuPDF is under the AGPL-3.0, or a commercial license from Artifex.** Fides uses it to render the pages for OCR, to read the text of digital PDFs and to write the PDF report (whose font, Nimbus Sans, is built into it); its layout code and model are part of it too (`pymupdf-layout` and `pymupdf4llm` are empty packages). The AGPL asks that whoever receives the software, or uses a changed version of it over a network, can get its complete source code under the AGPL. Artifex sells a commercial license for use that does not meet these terms. Two facts for the decision:
   - Cofidis receives the complete source code of Fides with the project.
   - If PyMuPDF ever has to go, `pypdfium2` (Apache-2.0 / BSD-3-Clause) and `pdfplumber` (MIT) are already in the image. Replacing it would touch the page rendering, the text reading and the PDF report (`src/extraction/`, `src/report/pdf.py`).
2. **MPL-2.0:** `certifi` (in the image) and `lightningcss` (a build tool, not in the image). The MPL covers only its own files: changed files must be published. Fides does not change them.
3. **LGPL:** GLib (Debian) and FFmpeg (inside `opencv-python-headless`) are used unchanged, as shared libraries.
4. **Fonts under the SIL Open Font License 1.1:** IBM Plex Sans and Plex Mono are built into the web app with their license (the `@fontsource` packages). The OFL allows this; the fonts may only not be sold on their own. The Fides wordmark is drawn from Newsreader (OFL-1.1) as outlines.
5. **The Cofidis logo** (`config/brand/cofidis-logo.png`) and colours come from Cofidis' brand toolkit and are Cofidis' trademark. Fides uses them only in the PDF report for Cofidis (CIPW-53). The toolkit's typeface, Gotham, is commercial and is not used.
6. **Apache-2.0 and the BSD licenses** ask to keep the license text with the software. The Python packages keep theirs in their `*.dist-info` folders, the Debian packages in `/usr/share/doc/<package>/copyright`, Tesseract in `/opt/tesseract/share/doc/tesseract/LICENSE` (copied there by the `Dockerfile`).

## Python packages

Every package of `requirements.lock`, so every package in the image. Licenses as the packages declare them (their metadata), read on 3 December 2026.

| Package | Version | License | Note |
| --- | --- | --- | --- |
| `annotated-doc` | 0.0.7 | MIT | |
| `annotated-types` | 0.8.0 | MIT | |
| `anthropic` | 2.13.0 | MIT | |
| `anyio` | 4.16.0 | MIT | |
| `certifi` | 2026.11.20 | MPL-2.0 | the root certificates for HTTPS |
| `cffi` | 2.1.1 | MIT-0 | |
| `charset-normalizer` | 3.5.3 | MIT | |
| `click` | 8.5.1 | BSD-3-Clause | |
| `cryptography` | 50.0.2 | Apache-2.0 OR BSD-3-Clause | |
| `docstring-parser` | 0.18.0 | MIT | |
| `et-xmlfile` | 2.0.0 | MIT | |
| `fastapi` | 0.165.0 | MIT | |
| `flatbuffers` | 25.12.19 | Apache-2.0 | |
| `h11` | 0.16.0 | MIT | |
| `httpcore` | 1.0.9 | BSD-3-Clause | |
| `httpcore2` | 2.16.2 | BSD-3-Clause | |
| `httpx` | 0.28.1 | BSD-3-Clause | |
| `httpx2` | 2.16.2 | BSD-3-Clause | |
| `idna` | 3.20 | BSD-3-Clause | |
| `iniconfig` | 2.3.1 | MIT | for the tests |
| `jiter` | 0.19.0 | MIT | |
| `lxml` | 6.1.3 | BSD-3-Clause | |
| `networkx` | 3.7 | BSD-3-Clause | |
| `numpy` | 2.5.5 | BSD-3-Clause | with parts under 0BSD, MIT, Zlib and CC0-1.0 |
| `onnxruntime` | 1.32.0 | MIT | |
| `opencv-python-headless` | 5.1.0.95 | Apache-2.0 | bundles third-party libraries, FFmpeg (LGPL-2.1) among them: `LICENSE-3RD-PARTY.txt` of the package |
| `openpyxl` | 3.1.5 | MIT | |
| `opentelemetry-api` | 1.45.2 | Apache-2.0 | |
| `packaging` | 26.4 | Apache-2.0 OR BSD-2-Clause | |
| `pandas` | 3.1.1 | BSD-3-Clause | |
| `pdfminer-six` | 20260107 | MIT | |
| `pdfplumber` | 0.11.11 | MIT | |
| `pillow` | 13.0.0 | MIT-CMU | |
| `pluggy` | 1.7.0 | MIT | for the tests |
| `protobuf` | 7.36.2 | BSD-3-Clause | |
| `psutil` | 7.2.2 | BSD-3-Clause | |
| `pycparser` | 3.12 | BSD-3-Clause | |
| `pydantic` | 2.14.4 | MIT | |
| `pydantic-core` | 2.50.5 | MIT | |
| `pydantic-settings` | 2.16.3 | MIT | |
| `pygments` | 2.21.0 | BSD-2-Clause | for the tests |
| `pymupdf` | 2.1 | AGPL-3.0 or Artifex commercial license | see *What needs attention*, 1 |
| `pymupdf-layout` | 2.1 | none: an empty package | required by `pymupdf` 2.x, whose license covers the layout code |
| `pymupdf4llm` | 2.1 | none: an empty package | required by `pymupdf` 2.x, as above |
| `pypdfium2` | 5.15.2 | Apache-2.0 OR BSD-3-Clause | bundles PDFium and the licenses of its parts |
| `pytesseract` | 0.3.13 | Apache-2.0 | |
| `pytest` | 9.2.0 | MIT | for the tests |
| `python-dateutil` | 4.0.0 | Apache-2.0 AND BSD-3-Clause | |
| `python-docx` | 1.2.0 | MIT | |
| `python-dotenv` | 1.2.4 | BSD-3-Clause | |
| `python-multipart` | 0.0.34 | Apache-2.0 | |
| `pyyaml` | 6.0.4 | MIT | |
| `rapidfuzz` | 3.14.6 | MIT | |
| `ruff` | 0.17.6 | MIT | for the linting |
| `sniffio` | 1.3.1 | MIT OR Apache-2.0 | |
| `starlette` | 1.10.0 | BSD-3-Clause | |
| `tabulate` | 0.10.0 | MIT | |
| `truststore` | 0.10.5 | MIT | |
| `typing-extensions` | 4.16.0 | PSF-2.0 | |
| `typing-inspection` | 0.4.5 | MIT | |
| `tzdata` | 2026.6 | Apache-2.0 | |
| `uvicorn` | 0.54.0 | BSD-3-Clause | |

## Web app

Built into the app (`web/dist`, served from the image):

| Package | Version | License | Note |
| --- | --- | --- | --- |
| `@fontsource/ibm-plex-mono` | 5.3.0 | OFL-1.1 | the font IBM Plex Mono |
| `@fontsource/ibm-plex-sans` | 5.3.0 | OFL-1.1 | the font IBM Plex Sans |
| `lucide-react` | 1.61.0 | ISC | icons |
| `react` | 19.3.1 | MIT | |
| `react-dom` | 19.3.1 | MIT | |
| `scheduler` | 0.28.0 | MIT | needed by `react-dom` |

Only to build and test the app, not in the image: 135 packages of `web/package-lock.json` (Vite, TypeScript, Vitest and what they need). MIT 88, Apache-2.0 25, MPL-2.0 12 (`lightningcss`, one package per platform), ISC 2, BSD-2-Clause 2, BSD-3-Clause 2, MIT-0 2, BlueOak-1.0.0 1, CC0-1.0 1.

## System components of the image

| Component | Version | License | Note |
| --- | --- | --- | --- |
| Debian 13 (trixie) | base of `python:3.12.16-slim-trixie` | each package its own (GPL, LGPL, MIT, BSD and others) | `/usr/share/doc/<package>/copyright` in the image |
| Python | 3.12.16 | PSF-2.0 | |
| Tesseract | 5.5.4 | Apache-2.0 | built from its source, unchanged |
| Leptonica (`libleptonica6`) | 1.84.1 | BSD-2-Clause | the image library of Tesseract |
| `libgomp1` | Debian 13 | GPL-3.0-or-later WITH GCC-exception-3.1 | the parallel runtime of Tesseract |
| `libgl1`, `libglib2.0-0` | Debian 13 | MIT-style (libglvnd), LGPL-2.1-or-later (GLib) | needed by OpenCV |
| Node.js | 22 | MIT | only in the build stage of the web app, not in the image |

## Models, fonts, pictures and data

| What | Where | License or owner |
| --- | --- | --- |
| Tesseract models `ces`, `eng` | `models/tessdata` | Apache-2.0 (`models/tessdata/README.md`) |
| Layout model of PyMuPDF | inside `pymupdf` | the license of PyMuPDF |
| IBM Plex Sans, IBM Plex Mono | web app | OFL-1.1 |
| Nimbus Sans, the font of the PDF report | built into PyMuPDF | the license of PyMuPDF |
| Fides logo | `docs/brand/logo`, web app | made by the team for the project; the wordmark is drawn from Newsreader (OFL-1.1) |
| Cofidis logo and colours | `config/brand/cofidis-logo.png`, `config/fides.yaml` | Cofidis' trademark, from its brand toolkit |
| Companies of the dataset and the code lists | `data/companies.csv`, `config/ares_codebooks.json` | public data of ARES, the register of the Ministry of Finance of the Czech Republic |
| Statements of the dataset | `data/raw` | not in the image (`.dockerignore`) |

## Keeping this page current

`tests/test_licenses.py` fails when a package of `requirements.lock` or a web package built into the app is missing here, has another version, or is listed here but no longer used. When a version changes, look at the license of the new version and update its row:

- Python: `python -c "from importlib.metadata import metadata as m; d = m('pymupdf'); print(d['License-Expression'] or d['License'])"`, or the page of the package on PyPI.
- Web: the `license` of the package in `web/package-lock.json`.
