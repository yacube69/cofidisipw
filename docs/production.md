# Fides in production: architecture, cost and compliance (CIPW-28)

What it takes to run Fides at Cofidis beyond the prototype. The same Docker image that runs on a laptop runs on Cofidis' server: nothing is rebuilt for production. The open questions for Cofidis are in CIPW-61.

## Architecture

```mermaid
flowchart LR
    A[Analyst's browser] -- HTTPS --> P[Reverse proxy<br/>Cofidis certificate,<br/>optionally Windows sign-on]
    P -- HTTP :8000 --> F
    subgraph S[Cofidis server]
        F[Fides container<br/>ghcr.io/yacube69/cofidisipw:x.y.z<br/>user fides, no root]
        V[(Volume outputs/<br/>fides.db: results, PDFs,<br/>corrections, users<br/>run logs)]
        F --- V
    end
    F -- IČO only --> R[ARES<br/>ares.gov.cz]
    F -- the numbers, never the PDF --> M[Mistral<br/>API or Cofidis' own server]
    G[GHCR or Cofidis' registry] -. image .-> F
```

- **One container per server.** It holds the web app, the API and the whole pipeline: page locator, Tesseract OCR with Czech data, parser, checks, ratios, bankruptcy models, rating, AI report and PDF.
  - Analysts use the web app. Bulk work runs from the command line in the same image: `docker compose run --rm fides python -m src.pipeline data/raw/ --out outputs/` (`docs/run.md`).
- **State lives in one volume,** `outputs/`. It holds the SQLite database (`fides.db`: results with their PDFs and corrections, users, sessions; CIPW-60) and the run logs.
  - Backup is a copy of the file. `storage.keep_days` deletes old results.
- **Sign-in:** local accounts and roles are built in (`auth.mode: local`, CIPW-62). Active Directory or SSO is Cofidis' choice (`docs/users.md`, CIPW-59).
- **HTTPS** is the reverse proxy's job, with Cofidis' certificate. Fides itself listens on plain HTTP inside the server.
- **Outgoing calls:**
  - ARES receives only the IČO.
  - The language model receives the assessment input: numbers, ratios, scores, company name and industry, never the PDF (`docs/llm.md`).
  - With a Mistral model on Cofidis' own server (`llm.url`), nothing leaves the network.
  - With `offline: true` nothing leaves at all: ARES falls back to its snapshot and the assessment is rule-based.
- **Updates:** a new version is a new image tag (`1.0.0`, `1.0.1`), and the tag in `docker-compose.yml` says which one runs. Rollback means going back to the previous tag; the database stays.
  - For a server without internet, every release has the image as a file (`fides-<version>.tar.gz`, `docker load`).
- **Audit:** every result names what produced it (`Result.audit`, CIPW-45): the version and commit, the settings hash, the OCR configuration, the prompt version and the model, the user, and every correction with its time. The run log has one line per stage.

### Scaling

Fides today is one process with one SQLite file. That is enough for a team of analysts: a request costs one database read, and the work is OCR (see below).

More is possible in two steps:
1. **Batch volumes:** several command-line containers can read PDFs in parallel, each writing its JSON results. No change is needed.
2. **Several web replicas behind a load balancer** need the database moved from SQLite to a database server (e.g. PostgreSQL). `src/storage.py` is the only module that touches it.

## Cost at scale

Fides reads the statements itself: there is **no fee per document for the extraction**, only server time. The language model is used only for the text of the AI report.

### Server time

Measured on a 6-core desktop (i5-8600K), the whole pipeline without the AI report (`docs/ocr.md`, CIPW-50):

| Statement | Time |
| --- | --- |
| Digital PDF (text layer) | a few seconds |
| Scan with the scanner's text layer (`26161516_2025`, 38 pages) | 24.6 s |
| Scan without a text layer (`27114147_2024`, 37 pages) | 70.7 s |

About half of the statement pages in our dataset are scans. As a mix we assume 50 % digital at 5 s, 25 % scans with a text layer at 25 s, and 25 % scans without one at 71 s. That gives **about 27 s of a 6-core server per statement**.

| Statements per month | Server time per month | Share of one 6-core server |
| --- | --- | --- |
| 100 | 45 min | 0.1 % |
| 1 000 | 7.5 h | 1 % |
| 10 000 | 75 h | 10 % |

One mid-size server is enough even at 10 000 statements a month; OCR uses every core it gets (`performance.ocr_workers`). Storage takes about 40 kB per result in the database plus the PDF, 0.1–6 MB in our dataset. At 10 000 a month that is up to about 60 GB a month of PDFs, which `storage.keep_days` limits.

### Language model (AI report)

The pipeline writes the AI report with two calls when `report.language` is `cs`: the English report, then its Czech translation (CIPW-24). Without a model the assessment is rule-based and nothing is paid. Measured sizes on the Mondi sample, converted to tokens at about 4 characters per token:
- **The report call:** a prompt of 11 600 characters and an assessment input of 11 000–15 000 characters, so about 7 000 input tokens. The answer is a JSON report of about 1 000–1 500 tokens.
- **The translation call:** about 2 000 input tokens and a similar answer.

So roughly **9 000 input and 3 000 output tokens per report**.

Prices change and depend on Cofidis' contract, so the code has no price (`llm.price_in_per_mtok`, `llm.price_out_per_mtok`). As an example only, at USD 0.40 per million input tokens and USD 2.00 per million output tokens, one report costs about **USD 0.01**:

| Reports per month | Language model (example prices) |
| --- | --- |
| 100 | ≈ USD 1 |
| 1 000 | ≈ USD 10 |
| 10 000 | ≈ USD 100 |

These example prices were Mistral's list prices for Mistral Medium 3 in 2025; Cofidis confirms its own (CIPW-61). With a Mistral model on Cofidis' own server there is no price per call, only that server's hardware. `llm.max_cost_usd` caps each call before it is sent.

**Compared with reading the statements by a vision model** (the baseline of CIPW-8): there the model reads every page as an image, so every document pays for the extraction itself, and the PDF leaves the company. In Fides the extraction is local and free per document, and the model sees only the verified numbers. Measured results of the comparison come with CIPW-8 and CIPW-19.

## Data and compliance

General points; Cofidis' own internal requirements decide (CIPW-61). We are not lawyers.

- **Where the data is:**
  - The PDFs, the extraction and the results stay on Cofidis' server.
  - The language model gets only the assessment input, and a model on Cofidis' own server keeps even that inside.
  - The AI report can be switched off: without a model the rule-based assessment stands in.
- **GDPR:** a statement names people, such as board members and the person who signed it, and ARES data names the company.
  - Fides keeps only what the analysis needs, sets the retention in `storage.keep_days`, and lets an admin delete a result.
  - Access goes by role: viewer, analyst or admin.
- **EU AI Act:** assessing the creditworthiness of **natural persons** is a high-risk use (Annex III).
  - Fides assesses companies from their statements, which is generally outside that category. The boundary must still be kept: a sole trader is a natural person.
  - Fides is built for human oversight. The rating is decided by fixed rules (R1–R9), not by the model; the model only writes the text, and every number in it is checked against the data (CIPW-17).
  - The analyst checks the values to review on the page and can correct them (CIPW-42). The recommendation is marked as indicative.
- **Image security:**
  - No secrets are in the image or the repository: keys come from `.env` or the environment, and a key in `config/fides.yaml` is refused.
  - The app runs without root rights (uid 10001).
  - The versions in the image are fixed (CIPW-64: base images, Tesseract, Python and web packages), so a release reads the same tomorrow as today. The other side of it: security updates do not come by themselves. They are taken over on purpose and measured again (`docs/ocr.md`, Versions), at the latest before each release.
  - Tesseract is built from the source of a fixed release (5.5.4), because Debian's 5.5.0 has open CVEs and reads the ground truth less well. A scanner that looks at Debian packages does not see a program built from source: watch the releases of Tesseract.
  - Cofidis should scan the image in its own registry. Automatic update requests (Dependabot) were tried and switched off on 22 October 2026; a `pip-audit` / `npm audit` step in CI would name known vulnerabilities and is not set up.
- **Licenses** (`docs/licenses.md`, CIPW-71): every component of the image with its license. PyMuPDF is under the AGPL-3.0 or a commercial license from Artifex; what that means for Cofidis' use is for its legal department to judge. The code of Fides carries no open-source license: it is the project output for Cofidis.
- **Maintenance:**
  - The parser follows the forms of Vyhláška 500/2002 Sb., and the line dictionary (`config/line_items.yaml`) must follow any change of the statutory forms.
  - IFRS statements and bank statements are not read; a note says so.

## Next steps

1. **A pilot with real analysts** on the Cofidis server, with the AI report on Cofidis' Mistral, sign-in by Cofidis' choice, and HTTPS.
2. **Statements by IČO:** fetch the filing from the public collection of documents (Sbírka listin) instead of uploading it.
3. **IFRS statements** (large companies, many annual reports).
4. **Learning from corrections:** collect the analysts' corrections (CIPW-42) to add label variants to the line dictionary and to measure the extraction on real use.
5. **PostgreSQL instead of SQLite** if several web replicas are needed.
6. **Rating rules from Cofidis:** the rules R1–R9 are a proposal until Cofidis names its criteria (`src/report/rating.py`, settings in `report.rating`).

## For the presentation (CIPW-20)

Three slides follow from this page:
1. **Architecture:** the diagram, one image on Cofidis' server, data stays inside.
2. **Cost:** extraction free per document, about 27 s of server time per statement, about USD 0.01 per AI report at example prices.
3. **Compliance and next steps:** human oversight, rules instead of the model for the rating, GDPR retention, the pilot.
