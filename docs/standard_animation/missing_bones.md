# missing_bones.md: ossa obbligatorie e ossa mancanti

Leggere solo se lo strato L1 segnala `REQUIRED_BONES: MISSING`.

## Ossa obbligatorie (21)
`Hips, Spine, Chest, Neck, Head,`
`LeftShoulder, LeftUpperArm, LeftLowerArm, LeftHand, RightShoulder, RightUpperArm, RightLowerArm, RightHand,`
`LeftUpperLeg, LeftLowerLeg, LeftFoot, LeftToes, RightUpperLeg, RightLowerLeg, RightFoot, RightToes`
Opzionali: dita (30), `Jaw`, `LeftEye`, `RightEye`. Mai obbligatorie: `UpperChest`, `Root`.

## Regola
Un osso obbligatorio mancante **non si ignora**: o si ricostruisce con le regole sotto (se riparabile) oppure si fa STOP. Dopo ogni riparazione: ricalcolare i pesi **solo** per i vertici nella zona toccata, poi rieseguire L3.
Ogni riparazione va scritta nel manifest (`repaired_bones: [{name, rule, confidence}]`) e **non** cambia `quality_gate_passed` in positivo: se l'integrità non passa, resta `false` (Regola 8).

## Regole di riparazione
| Osso mancante | Riparabile | Regola di costruzione | Sotto-condizione per STOP |
|---|---|---|---|
| `LeftToes` / `RightToes` | **Sì** | Parent `Foot`. `Foot.tail` = `Toes.head` = base delle dita: ~0.10 H davanti alla caviglia (-Y), quota 0.02 H. `Toes.tail` = punta: +0.05 H davanti, quota 0.01 H, snappato dentro la mesh (SDF ≤ 0). Specchio L/R esatto. Pesi: vertici del piede oltre la base delle dita (geodetici, max 4 influenze) → `Toes`, resto `Foot`. | piede non separabile dalla gamba (maglia fusa) |
| `Chest` | **Sì** | A metà tra `Spine` e `Neck` (0.72 H), collineare. | `Spine` e `Neck` coincidono |
| `Spine` | **Sì** | Tra `Hips` e `Chest` (0.62 H). | `Hips` e `Chest` coincidono |
| `Neck` | **Sì** (collo assente, es. `no_neck`) | Osso corto (≥ 1 cm) tra `Chest` e `Head`, collassato a base cranio. | testa non identificabile |
| `LeftShoulder`/`RightShoulder` | **Sì** | Da `Chest` a `UpperArm.head`, X = ±0.06 H, lunghezza ≥ 1 cm. | |
| `LeftHand`/`RightHand` | **Sì** se c'è l'avambraccio | `LowerArm.tail` + 0.108 H lungo la stessa direzione, dentro il volume. | mano non presente nella mesh |
| `Left/RightLowerArm`, `LowerLeg` | **No** | - | **STOP** → Skeleton Studio |
| `Left/RightUpperArm`, `UpperLeg`, `Foot` | **No** | - | **STOP** → Skeleton Studio |
| `Hips`, `Head` | **No** | - | **STOP** |

Se una riparazione ha `confidence < 0.6` (osso fuori volume dopo il clamping, lunghezza < 1 cm, collisione con un altro osso): STOP.

## Dopo la riparazione
1. L1: `REQUIRED_BONES: OK`.
2. Rigenerare i pesi delle zone toccate; verificare `0` vertici senza peso e somma = 1.
3. L3 (`rig_integrity`) deve restare PASS; se peggiora rispetto a prima: annullare la riparazione e STOP.
4. Il retargeting mappa `Toes` ↔ `ToeBase` (Mixamo).
