# Amazon design-reference real-asset pilot

## Runtime 1.1 amendment

A real authorized-asset trial exposed a case the synthetic baseline missed: at 780px, the computed maximum font size of condition text (15.6px) was below its minimum (18px). The loop therefore returned COPY_OVERFLOW even for short copy. Comparison cells had the same inverted range. The calling layouts now respect the minimum. Invalid typography parameters report TYPOGRAPHY_RANGE_INVALID; genuine overflow still fails without deleting text.

The initial renderer always centered the product in a fixed box. It could export a valid file while making the object appear to float or repeat the same composition everywhere. Optional per-asset `composition.desktop` / `composition.mobile` now position scene, background panels, product, contact shadow and exact text independently. This is a local compositor, not an image-generation model or a guarantee of photorealism.

## Optional normalized composition

For non-main single-unit records, use 0..1 canvas-relative x/y/width/height boxes for `scene`, `product`, `headline`, `body`, and `conditions`. `panels` is an optional array (maximum four) with hex fill and opacity. `shadow` is optional and requires a product. Copy boxes accept max_size/min_size in pixels, line_height, weight and hex fill. Every nonempty exact-copy field must have a box; no text may be silently omitted. Each exported viewport requires its own composition. Boxes must remain in canvas and outside the review footer. Products use contain/meet only, never crop or warp. Main images retain the existing fixed white-background reference path.

Scene light, scale and contact must still be visually checked. A composited shadow is not evidence of real measurements, compatibility or cleaning performance. Unsupported internal mechanisms remain blocked. Image bytes and scene provenance must exist before composition; an absent model result cannot be substituted with an invented receipt.

## Required real-asset acceptance

1. Recover authorized original product pixels and verify hashes against the source package; retain source and mask derivations locally.
2. Review current task-relevant facts. Record naming/source conflicts without updating canonical approvals or inventing prices.
3. Render the complete declared Gallery, Brand Hero/cards, static A+, individual carousel slides and comparison assets.
4. Decode all exports and compare exact copy, including condition text.
5. Run again unchanged: export hashes AND modification times remain identical.
6. Change one selected slide in a disposable copy: only its desktop/mobile images, SVGs and layout record change.
7. Simulate one missing asset in the disposable copy, restore it and resume only that asset.
8. Actually open Desktop and Mobile previews, test every Gallery and carousel item, look for broken images and inspect visual quality separately.

The six new regression cases are synthetic and contain no private products, source URLs or business facts. Model E2E, compositor QA, visual review, Seller Central validation and publication approval remain distinct. Private pilot artwork must not be committed to GitHub or described as publish-ready.
