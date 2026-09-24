from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills/amazon-listing-creative"

def read(path: str) -> str:
    return (SKILL / path).read_text(encoding="utf-8")

def test_amazon_page_contract_classifies_rules_and_capabilities():
    text = read("references/amazon-jp-page-structure-contract.md")
    for token in ("PLATFORM_HARD_RULE","AMAZON_OFFICIAL_BEST_PRACTICE","ACCOUNT_DEPENDENT","CATEGORY_DEPENDENT","INTERNAL_DESIGN_STANDARD","premium_aplus","AMAZON_FIDELITY_LAYER","INTERNAL_REVIEW_LAYER"):
        assert token in text

def test_product_reality_fails_closed_without_official_product_layer():
    text = read("references/product-reality-contract.md")
    assert "formal_product_layer_ready" in text
    assert "不得把 AI 近似产品当正式 Product Layer" in text

def test_capability_ownership_tracks_bundle_dependency():
    text = read("references/capability-ownership-contract.md")
    for token in ("Capability Owner","Required Product","Bundle Dependency","Included / Separate","Interaction Chain"):
        assert token in text

def test_mechanism_contract_has_four_evidence_levels():
    text = read("references/mechanism-visualization-contract.md")
    for token in ("REAL_MECHANISM","EVIDENCE_BACKED_DIAGRAM","FUNCTIONAL_ILLUSTRATION","CONCEPT_ONLY"):
        assert token in text

def test_visual_bible_covers_whole_page_system():
    text = read("references/page-visual-bible.md")
    for token in ("camera_lens_feel","technical_diagram_style","copy_density","product_scale","japanese_home_context"):
        assert token in text

def test_revision_freeze_requires_drift_report():
    text = read("references/revision-freeze-contract.md")
    for token in ("editable_assets","locked_assets","Changed","Unchanged","Unexpected Drift"):
        assert token in text
