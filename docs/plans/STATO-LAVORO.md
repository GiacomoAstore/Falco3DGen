# Stato Lavoro - Miglioramento Scheletro, Animazioni e Studio Editor

**Branch**: `feat/skeleton-animation-studio-v2`
**Ultimo aggiornamento**: 2026-11-18

- [x] **Fase 0 – Diagnosi**: Completata e verificata in Blender headless (roll L/R invertiti, bind pose non compensata, bug +Y/-Y e `trimesh`/`rotated_y_to_z`, bridge 19 ossa hardcoded, curve skeleton a 18 rami spuri, `ARMATURE_AUTO` fallito al 100% e bleed controlaterale fino al 55.5%).
- [x] **Fase 1 – Fondamenta**: Completata e verificata (`tests/test_phase1_foundations.py` 4/4 OK; `tests/test_branch_classification.py` 15/15 Tuning Set OK). Contratto `SkeletonGraph` v2, manifest (`rig_type`, `joints_origin`, `confidence`, `fallback_reason`), router + quality gate, bridge `--joints_json` variabile e selettore UI `auto/humanoid/manual/prop`.
- [x] **Fase 2 – Qualità Scheletro Umanoide**: Completata e verificata (`tests/test_phase2_humanoid_quality.py` OK; `tests/test_branch_classification.py` 15/15 Tuning Set e 4/4 Held-Out OK). ADR-002 (ibrido rest-pose + `-Y` facing), roll/assi specchiati (`max_mirror_err_m = 0.0`, `leg_foot_dot >= 0.9999`), skinning geodetico topologico generalizzato (0 vertici senza peso, bleed torso/controlaterale `0.0%` su 5 fixture + `dual_leg <= 0.623%` e `max_edge_stretch <= 4.394` su `real_fixture_paperino` 203k vertici, scheletro 22 ossa verificato).
- [ ] **Fase 3 – Animazioni Mocap & Non-Umanoidi**: Libreria locale `.bvh` con `index.json` + licenze verificate (`idle`, `walk`, `run`, `jump`, `crouch`, `combat`, `wave`, `spin`), retargeting con compensazione rest-pose e animazioni morfologiche per `generic` (`idle`, `walk`, `run`, `jump`) + pytest.
- [ ] **Fase 4 – Editor Scheletro, Skeleton & Animation Studio & Rinnovo UI**: 6 template, auto-fit curve skeleton + fallback bbox, clamping SDF al click, editing strutturale completo + Undo/Redo, interfaccia semplificata + test pytest + collaudo browser `http://localhost:7860`.
- [ ] **Fase 5 – Chiusura**: `docs/state/UNITY-CHECKLIST.md` + `Pixal3DAssetPostprocessor.cs` (NON VERIFICATO), aggiornamento `docs/state/` e `CHANGELOG.md`, verifica completa.
