#!/usr/bin/env bash
set -euo pipefail

python3 -m unittest discover -s visual-system/tests -p 'test_*.py' -v

python3 -m pytest -q skills/product-knowledge/tests
python3 -m pytest -q skills/project-context-resolver/tests
python3 -m pytest -q skills/project-memory-manager/tests
python3 -m pytest -q skills/switchbot-campaign-review/tests
python3 -m pytest -q skills/customer-review-intelligence/tests
python3 -m pytest -q skills/switchbot-japan-campaign/tests
python3 -m pytest -q skills/switchbot-japan-edm/tests

# Do not silently skip EBC image coverage tests when Pillow is missing.
python3 -c 'from PIL import Image'
python3 -m unittest discover -s skills/amazon-listing-creative/tests -p 'test_*.py' -v
node skills/amazon-listing-creative/tests/aplus_runtime_smoke.mjs

node skills/amazon-japan-pdp-generator/tests/production_safety_regression.mjs
node skills/amazon-japan-pdp-generator/tests/reference_system_regression.mjs
node --test skills/amazon-japan-pdp-generator/tests/delivery_runtime_regression.mjs skills/amazon-japan-pdp-generator/tests/delivery_composition_regression.mjs
if [[ "${CI:-}" == "true" ]]; then
  (cd skills/amazon-japan-pdp-generator && npx playwright install --with-deps chromium)
  node skills/amazon-japan-pdp-generator/tests/delivery_browser_regression.mjs
fi

# Report actual repository code fingerprints; this does not update generated locks.
python3 - <<'PY'
from pathlib import Path
import sys
sys.path.insert(0, 'scripts')
from runtime_contract import repository_file_hashes, tree_hash
for name in ('amazon-japan-pdp-generator', 'jp-commerce-content-flow'):
    print('DELIVERY_RUNTIME_SHA256', name, tree_hash(repository_file_hashes(Path('.'), 'skills/' + name)))
PY

find skills/edm-generator -type f -name '*.rb' -print0 | xargs -0 -n1 ruby -c >/dev/null
echo "PASS skill tests and EDM Ruby syntax checks"
