#!/usr/bin/env node
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

// DESIGN_REFERENCE is an explicit internal review route. Never manufacture the
// final_render_authorized flag or alter canonical Product Truth/Claim/Freeze.
const cli = process.argv.slice(2);
const targetAt = cli.indexOf('--delivery-target');
if (targetAt >= 0 && cli[targetAt + 1] === 'DESIGN_REFERENCE') {
  const value = name => { const at=cli.indexOf(name); return at<0?null:cli[at+1]; };
  try {
    const specPath=value('--spec'), output=value('--output');
    if (!specPath || !output) throw new Error('Usage: generate_pdp.mjs --delivery-target DESIGN_REFERENCE --spec <PRODUCT_PAGE_SPEC.json> --output <private-project-dir> [--asset-ids G02,A02] [--allow-paid-generation]');
    const { renderDesignReference } = await import('./delivery_runtime.mjs');
    const spec=JSON.parse(await fs.readFile(path.resolve(specPath),'utf8'));
    const result=await renderDesignReference(spec,path.resolve(output),{
      assetIds:value('--asset-ids')?.split(',').filter(Boolean),
      allowPaidGeneration:cli.includes('--allow-paid-generation'),
      "apiKey":process.env.OPENAI_API_KEY,
    });
    console.log(JSON.stringify({status:result.status,delivery_target:result.target,actual_ready_assets:result.ready_assets,expected_assets:result.expected_assets,changed:result.changed,unchanged:result.unchanged,issues:result.issues,preview:'preview/amazon_pdp_preview.html',ledger:'qa/reference-delivery.json',browser_qa:result.browser_qa,visual_qa:result.visual_qa,publish_ready:false},null,2));
    process.exitCode=result.status==='READY_FOR_DESIGN_REFERENCE_REVIEW'?0:1;
  } catch (err) {
    console.error(JSON.stringify({status:'REFERENCE_INPUT_OR_RUNTIME_ERROR',code:err.code||'INPUT_ERROR',message:err.message,publish_ready:false},null,2));
    process.exitCode=2;
  }
} else {
  if (targetAt >= 0) {
    console.error('Unsupported delivery target. This release adds DESIGN_REFERENCE only; production retains its existing authorised workflow.');
    process.exit(2);
  }
  // Original governed production path is kept compatible, without silently
  // converting a blocked production request into an internal-reference request.
  const { validateData } = await import("./pdp_lib.mjs");
  const { buildProductPageSpec, parseArgs, readSpec, readTemplateLibrary, validateSpec, writeSpecBundle } = await import("./spec_system.mjs");
  const { renderFromSpec } = await import("./render_v4.mjs");
  const { renderWorkbooksFromSpec } = await import("./workbook_renderer.mjs");
  const args = parseArgs(process.argv);
  if (!args.input || !args.output) {
    console.error("Usage: node scripts/generate_pdp.mjs --input <pdp-input.json> --output <output-dir> [--gate-mode pending|internal-test]");
    process.exit(2);
  }
  const inputFile = path.resolve(args.input);
  const outputDir = path.resolve(args.output);
  const skillDir = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
  const input = JSON.parse(await fs.readFile(inputFile, "utf8"));
  const inputValidation = validateData(input);
  if (inputValidation.errors.length) {
    console.error(JSON.stringify({ structural_gate: "Blocked", errors: inputValidation.errors, warnings: inputValidation.warnings }, null, 2));
    process.exit(1);
  }
  await fs.mkdir(outputDir, { recursive: true });
  await fs.mkdir(path.join(outputDir, "qa"), { recursive: true });
  const library = await readTemplateLibrary(skillDir);
  const spec = await buildProductPageSpec(input, inputFile, outputDir, library, args["gate-mode"] || "pending");
  const specErrors = validateSpec(spec, library);
  if (specErrors.length) {
    console.error(JSON.stringify({ structural_gate: "Blocked", spec_errors: specErrors }, null, 2));
    process.exit(1);
  }
  await writeSpecBundle(spec, outputDir);
  const persistedSpec = await readSpec(path.join(outputDir, "spec", "PRODUCT_PAGE_SPEC.json"));
  const renderResult = await renderFromSpec(persistedSpec, outputDir);
  const workbooks = await renderWorkbooksFromSpec(persistedSpec, outputDir);
  const report = {
    structural_gate: "Pass", publish_gate: persistedSpec.publish_gate.status,
    story_gate: persistedSpec.human_gates.story_approval.status,
    layout_gate: persistedSpec.human_gates.layout_approval.status,
    final_render: renderResult.status, spec_sha256: persistedSpec.meta.spec_sha256,
    product_images: persistedSpec.product_images.length,
    aplus_modules: persistedSpec.aplus_modules.length,
    aplus_content_units: persistedSpec.aplus_modules.reduce((sum, module) => sum + module.units.length, 0),
    workbooks: workbooks.length, warnings: inputValidation.warnings,
  };
  await fs.writeFile(path.join(outputDir, "qa", "generation.json"), `${JSON.stringify(report, null, 2)}\n`, "utf8");
  console.log(JSON.stringify(report, null, 2));
  if (renderResult.mobile_readability === "FAIL") process.exitCode = 1;
}
