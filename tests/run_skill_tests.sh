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
# Keep equal-named helper modules isolated across packages.
python3 -m unittest discover -s tests -p 'test_route_work.py'
python3 -m unittest discover -s tests -p 'test_skill_handoffs.py'
for suite in automations/project-health automations/commerce-ops automations/asset-ledger \
             skills/jp-product-review-tracker/tests skills/switchbot-jp-edm-review/tests \
             skills/switchbot-jp-kol-review/tests skills/amazon-generic-mobile-preview/tests; do
  python3 -m unittest discover -s "$suite"
done
node --test skills/amazon-generic-mobile-preview/tests/test_controls.mjs

# Do not silently skip EBC image coverage tests when Pillow is missing.
python3 -c 'from PIL import Image'
python3 -m unittest discover -s skills/amazon-listing-creative/tests -p 'test_*.py' -v
node skills/amazon-listing-creative/tests/aplus_runtime_smoke.mjs

node skills/amazon-japan-pdp-generator/tests/production_safety_regression.mjs
node skills/amazon-japan-pdp-generator/tests/reference_system_regression.mjs

find skills/edm-generator -type f -name '*.rb' -print0 | xargs -0 -n1 ruby -c >/dev/null
echo "PASS skill tests and EDM Ruby syntax checks"
