# Running Fides on your computer

A step-by-step guide for the team: how to start the web app, open it in the browser and show it to others. Everything runs on your own computer; the PDFs you upload never leave it.

## Quick start

With [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running:

1. In a terminal: `docker run --rm -p 8000:8000 -v fides-data:/workspace/outputs ghcr.io/yacube69/cofidisipw:1.1.0`
2. Wait for `Application startup complete` (the first time the image is downloaded, about 430 MB).
3. Open **http://localhost:8000**, open a sample or drop a PDF on the list.

The rest of this page explains each way in detail, and what to do when something goes wrong.

| Way | For | You need | First start |
| --- | --- | --- | --- |
| [A. Docker image](#a-docker-image) | trying the app, demos, testing | Docker Desktop | ~10 min (430 MB download) |
| [B. From the repository](#b-from-the-repository) | changing the code | Git, Python 3.11+, Tesseract, Node.js 22 | ~20 min |
| [C. Show it to others](#c-show-it-to-others-on-your-network) | a colleague on the same Wi-Fi | A or B running | 2 min |

Not sure which one? Take **A**: nothing but Docker has to be installed, and the image is the same one Cofidis gets.

## A. Docker image

1. **Install Docker.**
   - Windows and macOS: [Docker Desktop](https://www.docker.com/products/docker-desktop/). Windows asks for WSL 2 during the installation; accept it and restart the computer.
   - Linux: [Docker Engine](https://docs.docker.com/engine/install/).
2. **Start Docker Desktop** and wait until it shows *Engine running*.
3. **Start Fides** in a terminal (PowerShell, Terminal, any shell):

   ```bash
   docker run --rm -p 8000:8000 -v fides-data:/workspace/outputs ghcr.io/yacube69/cofidisipw:main
   ```

   The first start downloads the image (about 430 MB). The app is ready when the log shows `Application startup complete`. The volume `fides-data` keeps the analysed files and their corrections when the container stops; without `-v ...` they are gone with it.
4. **Open http://localhost:8000** in the browser.
5. **Stop it** with `Ctrl+C` in the terminal.

**Update** to the latest `main` (every merge to `main` publishes a new image):

```bash
docker pull ghcr.io/yacube69/cofidisipw:main
```

**With the repository cloned**, `docker compose up` runs the release named in `docker-compose.yml` (today `1.1.0`) with its settings: it keeps the database (`outputs/fides.db`) and the run logs in `outputs/` and restarts the app with Docker. `docker compose up --build` builds the image from the code you have instead. Stop it with `docker compose down`.

**Without internet** (a demo laptop, a server without access to GHCR): every GitHub release has the image as a file, `fides-<version>.tar.gz`, and its `docker-compose.yml`.

```bash
docker load -i fides-1.1.0.tar.gz      # once; then the image is on the computer
docker compose up                      # in the folder with docker-compose.yml
```

**The command line in the container** reads PDFs from the mounted `data/` and writes the results to `outputs/` (batch mode: a folder instead of a file):

```bash
docker compose run --rm fides python -m src.pipeline data/raw/26161516_2025_statement.pdf --out outputs/
docker compose run --rm fides python -m src.pipeline data/raw/ --out outputs/
```

**The accuracy of what Cofidis runs** is measured in the same image, not on your computer (`docs/ocr.md`, Versions):

```bash
docker compose build                                                      # the code you have, not the release
docker compose run --rm fides python scripts/evaluate_extraction.py
docker compose run --rm fides python scripts/versions.py                  # what read the pages
```

**No root rights.** The app runs in the container as the user `fides` (uid 10001), who may write only `outputs/`.
- Docker Desktop (Windows, macOS) needs nothing more.
- On Linux, a mounted `./outputs` must be writable for that user. Either set `FIDES_UID` and `FIDES_GID` in `.env` to the owner of the folder (`id -u`, `id -g`), or run `sudo chown -R 10001:10001 outputs`.
- When the folder is not writable, Fides stops at start with the message "Fides cannot write its database …".

The image is built for Intel/AMD processors. On a Mac with an Apple chip Docker Desktop runs it through emulation: it works, but OCR of a scan is slower.

## B. From the repository

For developers: you run the code of your branch, and changes show without building an image.

1. **Get the code.**

   ```bash
   git clone https://github.com/yacube69/cofidisipw.git
   cd cofidisipw
   ```

2. **Install Tesseract 5.** Only the program is needed: the Czech model ships with Fides (`models/tessdata`).

   | OS | Install |
   | --- | --- |
   | Windows | [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki) or `winget install UB-Mannheim.TesseractOCR` |
   | macOS | `brew install tesseract` |
   | Linux | `sudo apt install tesseract-ocr` |

3. **Install Python 3.11 or newer** ([python.org](https://www.python.org/downloads/)), then the packages:

   ```bash
   python -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

4. **Create `.env`** from the example:

   ```bash
   cp .env.example .env             # Windows: copy .env.example .env
   ```

   On Windows, set the path to Tesseract in it (the installer does not put it on `PATH`):

   ```
   TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
   ```

   Check that OCR works: `python scripts/hello_ocr.py` ends with `OK`.

5. **Build the web app once.** You need [Node.js](https://nodejs.org/) 22 LTS or newer.

   ```bash
   cd web
   npm ci
   npm run build
   cd ..
   ```

6. **Start Fides** and open **http://localhost:8000**:

   ```bash
   uvicorn src.api:app --port 8000
   ```

   Stop it with `Ctrl+C`.

**After `git pull`:** run `pip install -r requirements.txt` again, and `npm run build` in `web/` when something in `web/` changed. Otherwise `localhost:8000` shows the old screens.

**Working on the screens:** run the API and the Vite dev server side by side in two terminals, then open **http://localhost:5173**. Every saved change in `web/src` shows at once.

```bash
uvicorn src.api:app --reload --port 8000     # terminal 1, repository folder
npm run dev                                  # terminal 2, in web/
```

## C. Show it to others on your network

A colleague on the same Wi-Fi or office network can open the app running on your computer.

1. Start Fides so that it listens on the network:
   - Docker: the `docker run` command from A already does.
   - `docker compose`: in `docker-compose.yml` change `"127.0.0.1:8000:8000"` to `"8000:8000"`.
   - From the repository: `uvicorn src.api:app --host 0.0.0.0 --port 8000`.
2. Find your IP address:

   | OS | Command | Look for |
   | --- | --- | --- |
   | Windows | `ipconfig` | IPv4 Address, e.g. `192.168.1.23` |
   | macOS | `ipconfig getifaddr en0` | the address it prints |
   | Linux | `hostname -I` | the first address |

3. Your colleague opens **http://192.168.1.23:8000**, with your address instead of the example.
4. If Windows asks whether to allow access, allow it for **private networks** only.

**Careful:** without sign-in (`auth.mode: none`, the default) everyone who can open it can upload PDFs and open every stored result, including yours. Share it only on a network you trust, never on public Wi-Fi with real statements, and stop it when you are done, or switch on sign-in (section D).

## D. On a Cofidis server

What a shared server in Cofidis' network needs beyond section A; the questions for Cofidis are in CIPW-61. Architecture, cost at scale and compliance: `docs/production.md`.

| Topic | Today | Planned |
| --- | --- | --- |
| Language model of the AI report | Mistral: its API with `MISTRAL_API_KEY`, or a Mistral model on Cofidis' server (`llm.url`) | `docs/llm.md`, CIPW-58 |
| Sign-in and roles | local accounts with roles (`auth.mode: local`, CIPW-62) | Active Directory or SSO, if Cofidis chooses one: `docs/users.md`, CIPW-59 |
| Results and corrections | SQLite in `outputs/fides.db`, kept across restarts (CIPW-60); `storage.keep_days` deletes old ones | |
| HTTPS | none in Fides | a reverse proxy with Cofidis' certificate in front of port 8000 |
| Internet | ARES and Mistral's API, if allowed | without it: the ARES snapshot of our dataset and a model on Cofidis' server |

**Switch on sign-in** on the server:

1. In `.env`: `FIDES_AUTH__MODE=local` and `FIDES_AUTH__ADMIN_PASSWORD=` a long password. The admin account `admin` gets it at every start. Left empty, Fides writes a generated password to `outputs/admin-password.txt` at the first start: sign in with it, change it, delete the file.
2. `docker compose up -d`, then sign in as `admin`.
3. Add the team:

   ```bash
   docker compose exec fides python scripts/users.py add jnovak --role analyst
   ```

   The roles: *viewer* reads, *analyst* also uploads and corrects, *admin* also deletes results. The other commands: `password`, `role`, `disable`, `enable`, `list` (`docs/users.md`).
4. Put HTTPS in front of port 8000 (a reverse proxy with Cofidis' certificate), so no password travels over plain HTTP.

**Backup:** the file `outputs/fides.db` holds everything: results, PDFs, corrections, users. Copy it while Fides is stopped, or run `sqlite3 outputs/fides.db ".backup fides-copy.db"` while it runs.

## Using the app

- **Statements** is the first screen: every stored statement and six samples, with the rating, the bankruptcy models and what waits for verification. A sample opens at once, without OCR. Search by company, IČO or file; the logo brings you back here.
- **Analyse PDFs:** drop one or more on the list, or click *Add statements* to choose *Individual* or *Consolidated* statements and the pages. The files are read one after another; you can work with the others meanwhile.
  - A digital PDF takes seconds.
  - A scan is read by OCR: about half a minute on a 6-core computer, up to 4 minutes for a long annual report.
- **Statement pages:** Fides finds them automatically. When a long annual report gives few values, look up the pages of the balance sheet and the income statement in the PDF and enter them, e.g. `75-76` and `77`. When no statements are found, the case file offers the two fields at once.
- **What Fides reads:** Czech statements in the form of Vyhláška 500/2002 Sb., full or abbreviated, digital or scanned. IFRS statements (large companies, many annual reports) and bank statements are not read yet; a note above the result says so.
- **The case file** of a company starts with the verdict and *Can I rely on it?*. Under *Why* are the reasons; a click on one shows the place on the page it comes from. Below are the models, the structure of the balance sheet, the ratios against the limits and the way to the profit.
- **Verify** leads through what Fides is not sure of, one failed check at a time, next to the printed row. Choose or type the right amount; when the check holds, Enter saves it and opens the next. An amount marked *the check needs it* was computed, not read: take it only when the page prints it. The checks, ratios and the assessment are computed again at once (`docs/app.md`).
- **Statement** shows every line of both years, its box on the page, its checks and what uses it.
- **The assessment** is written by fixed rules whenever no AI model is connected, and a note says so (`docs/report.md`). No API key is needed.
- A *Mock data* banner marks a step that is not built yet and shows mock data.
- **Results are kept** in `outputs/fides.db` and survive a restart. On the case file, *Export PDF* downloads the report in Cofidis' layout, *Export Excel* the data, ratios and checks, and *Export JSON* the full result. *Save analysis* downloads a ZIP with the result and its PDF; *Open saved analysis* on the list opens it again on another computer, without reading it again.

More about the screens and the API: [app.md](app.md). All settings: [settings.md](settings.md).

## When something goes wrong

| Problem | Fix |
| --- | --- |
| `port is already allocated` or `address already in use` | Another program uses port 8000. Use another port, e.g. `docker run --rm -p 8080:8000 …` or `uvicorn src.api:app --port 8080`, and open http://localhost:8080. |
| `Cannot connect to the Docker daemon` / `docker: command not found` | Docker Desktop is not running or not installed (step A.1–2). |
| Docker Desktop: *WSL 2 installation is incomplete* | Run `wsl --update` in PowerShell, then restart Docker Desktop. |
| `TesseractNotFoundError` | Tesseract is not installed, or on Windows `TESSERACT_CMD` in `.env` points to the wrong place (step B.4). |
| `localhost:8000` shows `{"detail":"Not Found"}` | The web app is not built: run step B.5. |
| The screens look old after `git pull` | Rebuild the web app (step B.5), then reload the page with `Ctrl+F5`. |
| `npm ci` fails | Node.js is too old: install 22 LTS or newer. |
| An annual report gives few or no values | Read the notes above the result. For IFRS or bank statements, Fides does not read them yet. Otherwise enter the statement pages (see *Using the app*). |
| A scan takes very long | OCR uses every processor core: close other heavy programs. On a Mac with an Apple chip the Docker image runs emulated (see A); run it from the repository (B) instead. |
