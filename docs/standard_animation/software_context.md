# software_context.md: cosa fa già Falco3DGen e come si innesta questo standard

Leggere **prima** degli altri file. Fonti: `docs/state/` (snapshot 26 Novembre 2026), `GEMINI.md` (8 regole), `PROJECT.md`, `CHANGELOG.md` (fino a R0 Fix-3, 28 Novembre 2026).

> **Attenzione ai percorsi**: `docs/state/` cita `falco3dgen/…`, ma il CHANGELOG del 28 Novembre cita `pixal3d/…` (es. `pixal3d/utils/blender_rig_pipeline.py`, `pixal3d/rigging/…`). I nomi dei file sono gli stessi. Prima di modificare, verificare quale cartella esiste davvero nel repository e usare quella.

## Cosa esiste già (non reimplementare)
| Area | Stato |
|---|---|
| Rigger umanoide v2 | 19 ossa Mecanim (**senza Toes**), + 30 dita + Jaw/LeftEye/RightEye = 52 ossa, 5 blendshape |
| Skinning | geodetico difensivo zero-bleed (`assign_defensive_geodesic_weights`) |
| Animazioni | 8 clip BVH **procedurali** (CC0) retargettate da `mocap_retargeter.py`: `idle, walk, run, jump, crouch, combat, wave, spin` |
| Fallback | `_bake_procedural_humanoid_pack` (`--use_procedural_fallback`) |
| Re-bake rapido | `POST /api/rebake_animation`, slider `torso_dynamics, hip_bounce, head_stabilization, arm_amplitude, anim_speed` |
| Verifica | `rig_integrity` (gate hard-fail G0b), foot sliding in spazio mondo (`compute_world_space_foot_sliding()`), verificatore Unity **per nome** (`tests/unity/FalcoPhaseGUnityVerifier.cs`), test unitari e E2E Chrome |
| Provenance grafo | `SkeletonGraph.provenance` (`origin: auto/edited`); `/api/rig_animate_export` risponde `400` se `rig_type` esplicito confligge con un grafo `auto`; per grafi `edited` registra `graph_override` nei manifest |
| Contratto trasformazione | `transform_meta` (`center_x, center_y, min_z, scale, target_height, facing_flipped_180`) nei manifest e nelle risposte API |
| Piano in corso | Fase R (`docs/plans/phase-r-rig-animation-studio.md`: RigSpec, worker Blender, viewport Three.js, analisi clip sintetiche `R3a`) |
| Assi | -Y fronte, +X sinistra, +Z su, Z ∈ [0, 1.80 m] |

## Cosa aggiunge questo standard
| File | Uso concreto nel progetto |
|---|---|
| `skeleton.md`, `joint_limits.md` | riferimento per `skeleton_templates.py` e per i criteri di accettazione dei giunti |
| `anim_idle/walk/run/jump/wave.md` | valori target con cui **calibrare** `_eval_canonical_bvh_pose()` e i parametri di `_bake_procedural_humanoid_pack` |
| `anim_grab.md` | **clip nuova**: non esiste nelle 8 attuali. Va aggiunta ad `assets/mocap/` + `index.json` + `all_standard` (diventerebbe 9) + switcher UI |
| `validation.md` livello 2 | controlli su iperestensione, limiti, loop, piedi: oggi mancanti |

## Cosa questo standard NON copre ancora
Le clip `crouch`, `combat`, `spin` esistono nel software ma non hanno scheda qui. Se vuoi mantenerle coerenti con le altre, vanno scritte (`anim_crouch.md`, ecc.).

## Differenze da verificare nel codice (non le ho potute leggere)
1. **Durata del ciclo walk**: la checklist Unity riporta `walk` ≈ **1.967 s**; questo standard prevede **1.0 s** (24 frame, 120 passi/min). Se 1.967 s è un ciclo completo (2 passi), la camminata attuale è circa 61 passi/min, molto lenta. Prima di cambiare, leggere `_eval_canonical_bvh_pose()` e `anim_speed`.
2. **FPS e frame**: il software non documenta fps/durata delle altre clip. Allineare la tabella `CLIPS` di `validation.md` ai valori reali.
3. **Root motion**: non documentato; lo standard prevede una versione in place. Verificare cosa esporta oggi.
4. **Pose a ritmo procedurale**: le clip sono sinusoidali; le tabelle a keyframe di questo standard vanno convertite in ampiezze/fasi (es. ginocchio: 5°→60°, picco in swing) per essere usate in una formula.

## Regole di progetto da rispettare (GEMINI.md, 8 regole)
1. Collaudo di accettazione solo da **Web UI** (`http://localhost:7860`, Chrome/Brave); verifica `#server-status-pill` = `AI Ready | Blender Ready`.
2. Unit test, pytest e benchmark da terminale ammessi per iterare; l'accettazione finale resta da UI.
3. Dopo ogni modifica collaudata da UI, aggiornare `docs/state/`, `CHANGELOG.md` (`[Unreleased]`) e `docs/plans/`; niente iterazione conclusa senza documentazione allineata.
4. Browser gestito in automatico (`scripts/ensure_browser_ready.ps1`, porta 9222); **mai** chiedere all'utente di avviarlo.
5. Export **solo** in `exports/` (mai Unity esterno, Desktop, Downloads).
6. Lavorare **solo su `main`**, mai creare branch.
7. **Zero falsi verdi**: mai dichiarare PASS un export riggato/animato solo con il quality gate statico o con `avatarHuman=true` / `mappedBones>=19`. Servono `rig_integrity` **e**, per la qualità visiva, ispezione dei fotogrammi/render animati.
8. **Override trasparenti**: un override (es. `force_humanoid=true`) non deve falsificare `quality_gate_passed`, né scartare `pose_analysis`, `fallback_reason`, `riggability.warnings`. **Niente indici anatomici hardcoded** (es. `muscles[44]`): negli script Unity/Blender risolvere per nome (`HumanTrait.MuscleName`).
Più la regola globale: **Analisi → Piano → Esecuzione → Verifica**, due alternative, causa radice provata per ogni bug fix, niente "provo e vedo" (`12-REGOLE-E-PROCESSO.md`).

## Priorità consigliata (dalla documentazione stessa)
Il debito tecnico documentato dice che i difetti sui personaggi umanoidi vengono soprattutto da **stima dei giunti e skinning**, non dalle animazioni:
- G2b: `UpperArm.head` arretrata di 178 mm su Cavaliere T-pose
- G2+G3 / G5: strappi su pauldron e torace (`max=45.62x`)
- Homer in posa estrema: `rig_integrity` fallito su 7 controlli

Quindi: **prima** far passare `rig_integrity` e i criteri G2b su 3-4 personaggi di prova, **poi** calibrare le clip con questi file. Animare sopra un rig difettoso brucia token senza migliorare il risultato.

## Modifiche richieste al software (specifica, non ancora implementata)
**Prerequisito soddisfatto**: il piano Fase R (`docs/plans/phase-r-rig-animation-studio.md`, approvato il 28 Novembre 2026) è stato letto. Le modifiche S1-S7 vanno **dentro** quel piano (tabella sotto), non come percorso parallelo.
Non ho accesso al codice: questa è la specifica da dare all'agente di sviluppo, nel rispetto delle regole GEMINI (analisi → piano → esecuzione → verifica).

| # | Modifica | File probabili | Verifica |
|---|---|---|---|
| S1 | Aggiungere `LeftToes`/`RightToes` al template `humanoid` (21 ossa base). Flag `include_toes`, default ON, per poter tornare al comportamento 19 ossa. | `skeleton_templates.py`, `skeleton_graph.py` | test unitari `test_phase2_humanoid_quality.py` aggiornati (19 → 21) |
| S2 | Stima giunti Toes: `Foot.tail` = base dita (~0.10 H davanti alla caviglia), `Toes.tail` = punta (+0.05 H), dentro il volume (SDF ≤ 0), specchio L/R | `joint_estimator.py`, `sdf_clamping.py` | giunti interni, errore < 2.5% H su `fixture_canonical_tpose` |
| S3 | Pesi: vertici oltre la base delle dita → `Toes` | `blender_rig_pipeline.py` (`assign_defensive_geodesic_weights`) | 0 vertici senza peso, `rig_integrity.passed=true` |
| S4 | **Controllo ossa obbligatorie** `ensure_required_bones()` con le regole di `missing_bones.md`: ripara o segnala `requires_skeleton_editor`; scrive `repaired_bones` nel manifest | `riggability_checker.py`, `rig_and_animate.py` | nuovo test con fixture a cui si tolgono Toes/Chest/Neck |
| S5 | **Gate animazione a monte** (estende il G0b, che oggi controlla *dopo* il bake): se mancano ossa obbligatorie non riparabili, o `pose_severity=extreme_pose`, o `requires_skeleton_editor=true`, **non si producono clip** per default e la UI avvisa. Un override resta possibile solo se esplicito dell'utente, e allora (Regola 8) il manifest conserva `forced_override=true`, `quality_gate_passed=false`, `pose_analysis`, `warnings`, `animation_gate_overridden=true` con motivo; l'override non può mai produrre un PASS | `rig_and_animate.py`, `app.py`, `index.html` | UI: toast + nessun export animato senza override; con override manifest onesto; unit test di entrambi i casi |
| S6 | Retargeting: mappare `Toes` ↔ `ToeBase`; il rollio di camminata/corsa/salto usa `Toes` | `mocap_retargeter.py`, `_eval_canonical_bvh_pose()` | `test_phase3_mocap_animations.py` |
| S7 | Aggiornare i verificatori Unity (21/51/54 ossa mappate, **risoluzione per nome**, Regola 8), i test che oggi asseriscono 19/22/52 (es. `test_r0_*`, `test_phase_e_*`, `test_phase2_humanoid_quality`) e la documentazione | `tests/unity/FalcoPhaseGUnityVerifier.cs`, `UNITY-CHECKLIST.md`, `docs/state/`, `CHANGELOG.md` | Unity `allPassed=true`; ispezione visiva dei frame animati (Regola 7); Regola 3 |

## Integrazione con il piano Fase R (fonte: piano approvato 28 Novembre 2026)

Sequenza ufficiale su `main`: `R0 Fix-1/2/3 (fatti) → tag pre-rename + Rinomina pixal3d/→falco3dgen/ (commit atomico) → G2a-2 → R1a → R1b → R1c (fetta verticale sottile) → R2 (🛑 Cancello #1) → R3a (🛑 Cancello #2) → R3b → R3c → Step 3 Three.js → R4`.
Percorsi: prima di `Rinomina` il codice è in `pixal3d/`, dopo in `falco3dgen/`. Verificare l'esistenza del tag `pre-rename`.

| Modifica | Dove si inserisce | Come |
|---|---|---|
| **Rinomina** | commit #4 | **Atomico**: non mescolarci S1-S7. |
| S1+S2 (Toes nel template, stima giunti) | **R1a** (`templates/humanoid.json`) | **Due commit**: prima migrazione pura a JSON con test di parità `< 1e-5 m` (ancora 19 ossa); poi commit separato che aggiunge `LeftToes`/`RightToes` (21 ossa, `mecanim_slot`, `role`, `limits_deg` da `joint_limits.md`). Il test di parità del solo `humanoid` cambia di proposito nel secondo commit. |
| S4 (ossa obbligatorie) | **R1a** (validatore `RigSpec`: 21 slot obbligatori per `humanoid`) + riparazione `ensure_required_bones()` nell'engine | Regole in `missing_bones.md`. Il semaforo Mecanim di **R2** passa da 19+30+3 a **21+30+3**. |
| S3 (pesi Toes) | dopo R1a, **prima della fetta verticale sottile di R1c** | La fetta esporta FBX e verifica Unity: i Toes devono già pesare. |
| S7 (conteggi e verificatori per nome) | fetta sottile **R1c** e ogni gate successivo | Unity: 21/51/54; test che asseriscono 19/22/52 aggiornati. |
| S5 (gate a monte) | chiusura **R2** / apertura **R3a**, prima di produrre clip | Con override esplicito: manifest onesto (Regola 8). |
| S6 (retarget Toes↔ToeBase, rollio) | **R3a** (retarget per ruolo + generatore `biped`) | |

### Come questo standard alimenta la Fase R
| File dello standard | Diventa input di |
|---|---|
| `skeleton.md`, `missing_bones.md` | `templates/humanoid.json` (head/tail, roll, `role`, `mecanim_slot`), validatore e riparazione |
| `joint_limits.md` | `limits_deg` del `RigSpec` |
| `anim_idle/walk/run/jump.md` | parametri del generatore procedurale `biped` di **R3a** |
| `anim_wave.md`, `anim_grab.md` | clip brevi gestuali create con pose keyframe FK/IK sulla timeline (R3a); `grab` è una clip **nuova** (oggi le clip sono 8) |
| `validation.md` | metriche di accettazione, allineate a R3a (sotto) |
Non coperti: `quadruped`, `hexapod`, `serpent` (R3b/R3c) e le clip `crouch`, `combat`, `spin`.

### Metriche di accettazione (valori del piano, usati in validation.md)
| Metrica | Soglia |
|---|---|
| Violazione `limits_deg` | **0 frame** oltre 0.5° |
| Chiusura loop | ≤ 0.5° (rotazioni), ≤ 1.0 mm (root/piedi) |
| Foot sliding in appoggio (spazio mondo) | ≤ 15 mm sul ciclo |
| Penetrazione suolo | **0 frame** con Z < -2.0 mm |
| `pinned_limbs` | escursione ≤ 2.0° |
| `rig_integrity.passed` | `true` |

### Decisioni e fermate che spettano all'utente (l'agente non decide)
1. **Sorgente delle clip prima di R3a**: CMU reali (citazione `NSF EIA-0196217`), clip Mixamo/FBX/BVH locali via `custom_clip_path`, oppure solo generatori procedurali. Le 8 clip attuali sono sinusoidi: **non hanno micro-dettaglio inerziale né asimmetrie naturali**, e foot-lock e retargeter non possono inventarli. Le schede di questo standard migliorano ampiezze e fasi, non creano mocap.
2. **🛑 Cancello visivo #1 (fine R2)** e **🛑 #2 (fine R3a)**: l'agente si ferma e attende il giudizio dell'utente.
3. **Ogni override** (`force_humanoid`, grafo `edited`) resta dichiarato nel manifest (Regola 8).

Per ogni punto: una iterazione, verifica (UI + test), una riga nel CHANGELOG, poi il successivo.
