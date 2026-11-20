# Project: Falco3DGen (Multi-View 3D Reconstruction)

## Architecture
- **Frontend SPA** (`index.html`): Modern dark glassmorphic UI featuring original geometric SVG Falcon logo, coordinated 4-slot multi-angle studio (Front 0°, Right 90°, Back 180°, Left 270°) with illuminated Angle Radar HUD, preserved infinite auto-scrolling model carousel with range slider sync and 3D model loading, and interactive `<model-viewer id="main-3d-viewer">` viewport.
- **Backend API & Generative Pipeline** (`app.py`): FastAPI / Gradio application serving `index.html` and REST/RPC endpoints. Powered by `Falco3DGenMVImageTo3DPipeline` and `DinoV3ProjMultiViewFeatureExtractor` with `multiview_fusion="average"` for mathematically unified single-view and multi-view 3D reconstruction using existing flow-matching denoiser checkpoints. Headless Blender auto-rigging pipeline.
- **Test Infrastructure**: Multi-suite non-regression testing inside Docker container `falco3d-pipeline` + automated browser end-to-end testing via native Chrome DevTools Protocol (CDP) on Google Chrome / Brave against `http://localhost:7860` in strict compliance with `GEMINI.md`.

## Feature Inventory
| # | Feature | Description | Milestone | Source |
|---|---------|-------------|-----------|--------|
| 1 | Rebranding Falco3DGen | Update page titles, headers, meta tags, and export filenames to Falco3DGen | M1 | R1 |
| 2 | Original Falcon SVG Logo | High-impact geometric vector falcon SVG integrated into header and branding | M1 | R1 |
| 3 | Modern "Effetto Wow" UI | Polished dark glassmorphic theme, responsive layouts, glowing accents, radar HUD | M1 | R2 |
| 4 | Scrollable Model Carousel | Infinite scrolling carousel / gallery for existing models with slider and quick-load | M1 | R2 |
| 5 | Multi-View Upload UI | 4-slot studio layout (Front 0°, Right 90°, Back 180°, Left 270°) with batch drop & tags | M1 | R3 |
| 6 | Backend Multi-Angle Pipeline | Unified multi-view pipeline integration in app.py with camera projection and view bundle | M1 | R3 |
| 7 | Non-Regression Test Suite | Validation of 5 core test suites inside Docker container falco3d-pipeline | M2 | R4 |
| 8 | Browser Web UI E2E Acceptance | E2E browser test on Chrome/Brave via CDP at http://localhost:7860 (upload, gen, 3D, export) | M3 | R4 |

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|------|-------|-------------|--------|
| 1 | Falco3DGen Core Implementation | Rebranding, Falcon SVG Logo, Modern UI, Carousel, Multi-View Upload UI & Backend Pipeline | none | DONE |
| 2 | Non-Regression Suite Verification | Execution of 5 algorithmic test suites in Docker container | M1 | DONE |
| 3 | Browser E2E Acceptance Validation | Execution of E2E browser acceptance suite via Chrome/Brave CDP at http://localhost:7860 | M1, M2 | DONE |

## Code Layout
- `index.html`: Web UI SPA (HTML5, modern CSS, ES Modules)
- `app.py`: FastAPI / Gradio application server, multi-view endpoints, `/app_config`, `/api/models`
- `tests/`: Existing test suites and fixtures (`test_lineart_detector.py`, `test_rigging_metrics.py`, `test_phase2a1_unified.py`)
- `tests/test_e2e_browser.py`: Browser E2E acceptance test runner via Chrome DevTools Protocol
