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


def test_skill_integrates_production_contracts_and_nine_direction_gate():
    text = read("SKILL.md")
    for token in (
        "Amazon Page Structure Map",
        "Product Reality Packet",
        "Capability Ownership Matrix",
        "Mechanism Visualization Level",
        "Page Visual Bible",
        "9 个不同视觉解释方向",
        "AMAZON_FIDELITY_LAYER",
    ):
        assert token in text

def test_mode_contract_requires_nine_distinct_visual_directions():
    text = read("references/mode-contracts.md")
    assert "First-round 9-Direction Exploration" in text
    assert "Visual Mother Idea" in text
    assert "Visual Mechanism" in text
    assert "Conversion Rationale" in text
    assert "Deep-dive Recommendation" in text

def test_brand_comparison_and_without_copy_extensions():
    brand = read("references/brand-story-contract.md")
    comparison = read("references/comparison-contract.md")
    fidelity = read("references/copy-visual-fidelity.md")
    assert "3–4 Brand Proof Cards" in brand
    assert "EVOLUTION_COMPARE" in comparison
    assert "Past Problem → Upgrade → New Experience" in comparison
    assert "Without Copy Test" in fidelity
    assert "Mechanism / Evidence / Scale / Installation / Compatibility" in fidelity
