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
# Weekly, on a schedule (RUN_FROM and RUN_TO default to the last 7 days; CYBERKG_SPACE is restarted after the
# push so it loads the new public graph):
#
#   hf jobs scheduled run "17 2 * * 1" --flavor cpu-upgrade --timeout 6h --name cyberkg-weekly \
#     --secrets HF_TOKEN --secrets CYBERKG_PUBLIC_SALT -e CYBERKG_REF=main \
#     -e CYBERKG_PRIVATE_DATASET=<user>/cyberattack-graph-private -e CYBERKG_PUBLIC_DATASET=<user>/cyberattack-graph \
#     -e CYBERKG_SPACE=<user>/cyberattack-graph docker.io/adfreiburg/qlever:latest \
#     bash -c 'curl -sSL https://raw.githubusercontent.com/taferh/cyberattack-dashboard/$CYBERKG_REF/scripts/hf-job.sh | bash'
#
# Without CYBERKG_PRIVATE_DATASET nothing is pulled or pushed (a dry run). CYBERKG_CONFIG names a JSON file in
# the repository that overrides the default sources (for example tests/fixtures/dry-run.json).
set -euo pipefail
RUN_TO=${RUN_TO:-$(date -u +%F)}
RUN_FROM=${RUN_FROM:-$(date -u -d "$RUN_TO - 7 days" +%F)}
REF=${CYBERKG_REF:-main}
WORK=${CYBERKG_WORK:-/tmp/cyberkg-work}
mkdir -p /tmp/cyberkg && cd /tmp/cyberkg
if [[ -n "${CYBERKG_SRC:-}" ]]; then
  cp -r "$CYBERKG_SRC"/. .           # a local checkout, for testing this script
else
  curl -sSL "https://codeload.github.com/taferh/cyberattack-dashboard/tar.gz/refs/heads/$REF" | tar xz --strip-components=1
fi
python3 -m venv /tmp/cyberkg-venv
/tmp/cyberkg-venv/bin/pip install -q --disable-pip-version-check rdflib pyshacl trafilatura huggingface_hub pillow
PY="env PYTHONPATH=/tmp/cyberkg/src /tmp/cyberkg-venv/bin/python"
export ENGINE=native QLEVER_MEMORY=${QLEVER_MEMORY:-4GB}
if [[ -n "${CYBERKG_PRIVATE_DATASET:-}" ]]; then
  $PY -c "from cyberkg import hub; from pathlib import Path; print('pulled', len(hub.pull(Path('$WORK'), '$CYBERKG_PRIVATE_DATASET')), 'files')"
fi
$PY -m cyberkg run --work "$WORK" --from "${RUN_FROM:?}" --to "${RUN_TO:?}" ${CYBERKG_CONFIG:+--config "$CYBERKG_CONFIG"}
if [[ -n "${CYBERKG_PRIVATE_DATASET:-}" ]]; then
  $PY -c "from cyberkg import hub; from pathlib import Path; hub.push(Path('$WORK'), '$CYBERKG_PRIVATE_DATASET', '${CYBERKG_PUBLIC_DATASET:-}', 'run $RUN_FROM to $RUN_TO')"
  if [[ -n "${CYBERKG_SPACE:-}" ]]; then
    $PY -c "from huggingface_hub import HfApi; HfApi().restart_space('$CYBERKG_SPACE')" || echo "Space restart failed"
  fi
fi
cat "$WORK/build/run-report.json"
