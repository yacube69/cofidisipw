# Fides: one container with the web app, the API and the pipeline (Tesseract with Czech data included).
#   docker build -t fides .
#   docker run --rm -p 8000:8000 fides          -> open http://localhost:8000
#
# Every version that can change what Fides reads is fixed (CIPW-64): the base images by digest, Tesseract by the commit
# of its release, the Python packages in requirements.lock. The image changes only when one of these
# is changed on purpose; how to do that: docs/ocr.md, "Versions".

# 1) The web app (React + TypeScript in web/), built to static files
FROM node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# 2) Tesseract from its source: Debian 13 has 5.5.0, which finds fewer lines of our scans (docs/ocr.md, "Versions").
#    The commit of the release is checked, so the code cannot change behind its name. Its Apache-2.0 license goes
#    with it into the image (docs/licenses.md).
FROM python:3.12.16-slim-trixie@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b AS tesseract
ARG TESSERACT_VERSION=5.5.4
ARG TESSERACT_COMMIT=7e548e6eff172f38f97664afe7f7ce40db36c8d6
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates git automake libtool pkg-config g++ make libleptonica-dev=1.84.1-4 \
    && git clone -q --depth 1 --branch "$TESSERACT_VERSION" https://github.com/tesseract-ocr/tesseract.git /src \
    && cd /src && test "$(git rev-parse HEAD)" = "$TESSERACT_COMMIT" \
    && ./autogen.sh \
    && ./configure --prefix=/opt/tesseract --disable-doc --disable-graphics --disable-static CXXFLAGS=-O2 \
    && make -j"$(nproc)" && make install \
    && install -D -m 644 LICENSE /opt/tesseract/share/doc/tesseract/LICENSE

# 3) Python, Tesseract and the API, which also serves the built web app
FROM python:3.12.16-slim-trixie@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

# What OCR depends on, with the exact version in Debian 13 (trixie). When Debian replaces it, the build stops here with
# "Version ... was not found" instead of taking another one. The OCR models are models/tessdata.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libleptonica6=1.84.1-4 libgomp1 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=tesseract /opt/tesseract /opt/tesseract
RUN echo /opt/tesseract/lib > /etc/ld.so.conf.d/tesseract.conf && ldconfig
ENV PATH=/opt/tesseract/bin:$PATH TESSDATA_PREFIX=/workspace/models/tessdata

WORKDIR /workspace
# requirements.lock has every package with ==, also the ones the others need, so nothing else is installed
COPY requirements.lock .
RUN pip install --no-cache-dir --no-deps -r requirements.lock && pip check

COPY . .
COPY --from=web /web/dist web/dist

# The image has no .git folder: CI passes the commit so every result's audit block names the code (CIPW-45)
ARG GIT_COMMIT=""
ARG GIT_DESCRIBE=""
ENV FIDES_GIT_COMMIT=${GIT_COMMIT} FIDES_GIT_DESCRIBE=${GIT_DESCRIBE}

# The app runs as a user without root rights (CIPW-47), uid 10001. It can write only outputs/: the database
# (results, users), the run logs and the caches. The code is read-only for it, so no bytecode files are written.
RUN useradd --create-home --uid 10001 --user-group fides \
    && mkdir -p /workspace/outputs \
    && chown fides:fides /workspace/outputs
ENV PYTHONDONTWRITEBYTECODE=1
USER fides

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000"]
