#!/usr/bin/env bash
# One pipeline run inside the QLever image, as a Hugging Face Job (ADR 0028), or anywhere with that image.
#
#   hf jobs run --flavor cpu-upgrade --timeout 6h \
#     --secrets HF_TOKEN --secrets CYBERKG_PUBLIC_SALT \
#     -e CYBERKG_REF=claude/adoring-ramanujan-jbv9yx -e RUN_FROM=2026-12-12 -e RUN_TO=2026-12-19 \
#     -e CYBERKG_PRIVATE_DATASET=<user>/cyberattack-graph-private -e CYBERKG_PUBLIC_DATASET=<user>/cyberattack-graph \
#     docker.io/adfreiburg/qlever:latest \
#     bash -c 'curl -sSL https://raw.githubusercontent.com/taferh/cyberattack-dashboard/$CYBERKG_REF/scripts/hf-job.sh | bash'
#
# Without CYBERKG_PRIVATE_DATASET nothing is pulled or pushed (a dry run). CYBERKG_CONFIG names a JSON file in
# the repository that overrides the default sources (for example tests/fixtures/dry-run.json).
set -euo pipefail
REF=${CYBERKG_REF:-main}
WORK=${CYBERKG_WORK:-/tmp/cyberkg-work}
mkdir -p /tmp/cyberkg && cd /tmp/cyberkg
if [[ -n "${CYBERKG_SRC:-}" ]]; then
  cp -r "$CYBERKG_SRC"/. .           # a local checkout, for testing this script
else
  curl -sSL "https://codeload.github.com/taferh/cyberattack-dashboard/tar.gz/refs/heads/$REF" | tar xz --strip-components=1
fi
python3 -m venv /tmp/cyberkg-venv
/tmp/cyberkg-venv/bin/pip install -q --disable-pip-version-check rdflib pyshacl trafilatura huggingface_hub
PY="env PYTHONPATH=/tmp/cyberkg/src /tmp/cyberkg-venv/bin/python"
export ENGINE=native QLEVER_MEMORY=${QLEVER_MEMORY:-4GB}
if [[ -n "${CYBERKG_PRIVATE_DATASET:-}" ]]; then
  $PY -c "from cyberkg import hub; from pathlib import Path; print('pulled', len(hub.pull(Path('$WORK'), '$CYBERKG_PRIVATE_DATASET')), 'files')"
fi
$PY -m cyberkg run --work "$WORK" --from "${RUN_FROM:?}" --to "${RUN_TO:?}" ${CYBERKG_CONFIG:+--config "$CYBERKG_CONFIG"}
if [[ -n "${CYBERKG_PRIVATE_DATASET:-}" ]]; then
  $PY -c "from cyberkg import hub; from pathlib import Path; hub.push(Path('$WORK'), '$CYBERKG_PRIVATE_DATASET', '${CYBERKG_PUBLIC_DATASET:-}', 'run $RUN_FROM to $RUN_TO')"
fi
cat "$WORK/build/run-report.json"
