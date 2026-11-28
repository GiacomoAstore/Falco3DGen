# layers.md: lavoro a strati con gate (leggere per primo, ~1 minuto)

**Regola madre: non si passa allo strato N+1 se lo strato N non è PASS. Mai animare su un rig difettoso.**
Ogni strato: un file da leggere, un comando di verifica, un esito di una riga. Niente altro.

| Strato | Obiettivo | Leggere solo | Verifica (esito) | Gate per proseguire |
|---|---|---|---|---|
| L0 | Contesto | `software_context.md` (una volta) | nessuna | - |
| L1 | Ossa presenti (21 base, Toes inclusi) | `skeleton.md` | `REQUIRED_BONES: OK` | nessun osso obbligatorio mancante |
| L2 | Ossa mancanti riparate | `missing_bones.md` (solo se L1 fallisce) | L1 di nuovo OK | riparate o STOP con `requires_skeleton_editor` |
| L3 | Integrità rig e pesi | `validation.md` livello 1 | `rig_integrity.passed=true`, `quality_gate_passed=true`, `pose_severity != extreme_pose` | **tutti e tre veri** |
| L4 | Mappa assi (una tantum) | `validation.md` ("Mappa assi") | mappa scritta in `skeleton.md` | mappa completa, L/R speculari |
| L5 | Una clip per volta, nell'ordine: idle → walk → run → jump → wave → grab | `joint_limits.md` + **solo** la scheda della clip | script livello 2 sulla clip (`VALIDATION_OK`) | clip PASS, poi la successiva |
| L6 | Collaudo e export | `validation.md` livello 3 | UI: 0 errori console, 8 (o 9) clip, **ispezione visiva dei frame animati** | PASS |

## Regole vincolanti del progetto (GEMINI.md 7 e 8)
- **Zero falsi verdi**: `PASS` richiede `rig_integrity` **e** ispezione visiva dei fotogrammi animati. `avatarHuman=true`, `mappedBones>=19` o il quality gate statico **non bastano**.
- **Override trasparenti**: se l'utente forza (`force_humanoid`), l'esito resta `FAIL`/`OVERRIDE` finché i gate non passano davvero; mai scrivere `quality_gate_passed=true` né nascondere `warnings`.
- **Niente indici hardcoded** negli script (ossa/muscoli/canali sempre per nome).

## Fermate che spettano all'utente
- Prima di L5 su R3a: l'utente deve aver deciso la **sorgente delle clip** (vedi `software_context.md`). Non sceglierla tu.
- 🛑 Cancello visivo #1 (fine R2) e #2 (fine R3a): STOP e attendere il giudizio.
- Commit **atomici** nell'ordine del piano; la `Rinomina` non si mescola con altre modifiche.

## Gate bloccanti (l'agente DEVE fermarsi e riferire, non proseguire)
1. Manca un osso obbligatorio non riparabile (vedi `missing_bones.md`). Vale per il template `humanoid`; per `biped_nonhuman` o grafi `edited` con ossa extra/mancanti il piano R3a ammette il **retarget per ruolo**: si procede solo se `rig_integrity` passa, annotando `Toes` assente e usando il rollio con solo `Foot`.
2. `rig_integrity.passed = false` o `quality_gate_passed = false`.
3. `pose_severity = extreme_pose` (prima Skeleton Studio).
4. `requires_skeleton_editor = true` nel manifest.
5. Giunti fuori dal volume (SDF > 0) dopo il clamping.
6. Qualunque violazione di `joint_limits.md` nella clip appena creata.

In caso di gate: scrivere **una riga** `GATE <n> FALLITO: <causa> -> <azione>` e attendere. Si prosegue solo se l'utente concede un override **esplicito**: in quel caso l'esito di ogni strato successivo è `OVERRIDE`, mai `PASS`. Non tentare di "far passare" l'animazione abbassando soglie, aumentando tolleranze o ignorando il controllo.

## Risparmio di token (regole operative)
1. Leggi **un solo file per strato**; mai caricare tutta la cartella. `joint_limits.md` solo in L5.
2. Non incollare file, tabelle o log interi in chat: cita solo il numero di riga o il valore che fallisce.
3. Output di ogni verifica: **max 10 righe**, solo errori (`[:10]`), mai l'elenco completo dei frame.
4. Un cambiamento alla volta, poi verifica. Dopo un fix rilancia **solo** il controllo che era fallito.
5. Per modificare solo animazioni usa il **re-bake** (`POST /api/rebake_animation`, ~1.5 s), non rigenerare mesh né riavviare l'intera pipeline.
6. Massimo **2 tentativi di riparazione** per strato. Al terzo fallimento: STOP e riferisci (causa radice provata, non ipotesi).
7. Prima di agire: 3 righe (problema, due alternative, scelta). Dopo: 1 riga di esito. Niente riassunti lunghi.
8. Non rileggere file già letti nella stessa sessione, se non modificati.
9. Se un valore manca nelle schede, **non inventarlo**: usa quello dello standard o dichiara l'assunzione in una riga.
10. Dopo ogni strato PASS annota in `docs/state/` una riga e in `CHANGELOG.md` `[Unreleased]` (Regola 3 di GEMINI.md), non un report.
11. Per l'ispezione visiva scegli pochi frame chiave (es. contatto, passing, apice) e ispezionali, non l'intera clip.

## Formato di report (unico ammesso)
```
L<n> <PASS|FAIL|STOP> | <valore chiave> | <azione successiva>
```
Esempio: `L3 FAIL | head_arm_bleed=15.9% (>3.0) | riparo pesi testa/braccia, tentativo 1/2`
