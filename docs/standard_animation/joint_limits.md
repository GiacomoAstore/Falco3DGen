# joint_limits.md: limiti articolari (gradi)

Convenzione: flessione +, estensione -; abduzione +, adduzione -; rotazione interna +, esterna -.
Qualunque keyframe fuori da questi range è un errore. Nomi bone: Mecanim (vedi `skeleton.md`).

## Tronco e testa
| Bone | Flessione/Estensione | Inclinazione laterale | Rotazione (yaw) | Note |
|---|---|---|---|---|
| Hips (rispetto al mondo) | -20 / +45 | ±20 | ±45 | radice |
| Spine | -10 / +35 | ±15 | ±20 | |
| Chest | -10 / +30 | ±12 | ±20 | somma Spine+Chest: flessione max 65°, yaw 40° |
| Neck | -30 / +35 | ±30 | ±45 | |
| Head | -20 / +25 | ±15 | ±35 | somma Neck+Head: yaw max 80° |
| Jaw (opz.) | 0 / +25 (apertura) | non usata | ±5 | |
| LeftEye / RightEye (opz.) | ±30 | non usata | ±40 | |

## Braccio
| Bone | Flessione/Estensione | Abduzione/Adduzione | Rotaz. interna/esterna |
|---|---|---|---|
| LeftShoulder / RightShoulder (clavicola) | avanti +15 / indietro -10 | su +20 / giù -10 | non usata |
| UpperArm | -50 / +180 | -30 (incrocio) / +170 | -90 / +70 |
| LowerArm | 0 / +150 (estensione -5 max) | non usata | pronazione/supinazione ±80 |
| Hand | -70 / +70 (flex/ext polso) | radiale +20 / ulnare -30 | non usata |

Spalla complessiva = clavicola + UpperArm; ripartire ~1/5 sulla clavicola quando l'elevazione supera 90°.
Twist massimi accettati da Unity (checklist): UpperArm < 75°, LowerArm < 75°, UpperLeg e LowerLeg < 75° (valori misurati oggi: 15°/10°/0.3°/0.1°).

## Dita (30 ossa, opzionali)
| Bone | Flessione | Estensione | Abduzione |
|---|---|---|---|
| `*IndexProximal`, `*MiddleProximal`, `*RingProximal`, `*LittleProximal` (MCP) | 0 / 90 | -20 | ±20 |
| `*…Intermediate` (PIP) | 0 / 110 | 0 | 0 |
| `*…Distal` (DIP) | 0 / 80 | 0 | 0 |
| `*ThumbProximal` | 0 / 50 | -20 | ±40 (opposizione) |
| `*ThumbIntermediate` | 0 / 60 | -10 | 0 |
| `*ThumbDistal` | 0 / 80 | 0 | 0 |
Le tre falangi di un dito flettono insieme: Intermediate ≈ 1.0× Proximal, Distal ≈ 0.7× Intermediate.

## Gamba
| Bone | Flessione/Estensione | Abduzione/Adduzione | Rotaz. interna/esterna |
|---|---|---|---|
| UpperLeg | -20 / +120 | -25 / +45 | -45 / +35 |
| LowerLeg (ginocchio) | **0** / +140 | non usata | ±5 al massimo |
| Foot | dorsiflessione +20 / plantarflessione -45 | inversione +25 / eversione -15 | ±10 |
| Toes | +60 / -40 | non usata | non usata |

**Il ginocchio non va mai in iperestensione** (flessione ≥ 0°). Il gomito idem (≥ -5°). Tolleranza di verifica: **0 frame oltre 0.5°** dai limiti (stessa metrica di `RigSpec.limits_deg` in R3a). I valori di questa tabella sono la sorgente per `limits_deg` del template `humanoid`.

## Limiti combinati
- Non attivare insieme flessione anca > 100° e abduzione > 30°
- Con braccio sopra la testa (flessione spalla > 150°), la rotazione esterna non supera -40°
- Torsione totale polso + avambraccio ≤ 120°
- Ginocchio: se l'anca è estesa < -10°, flessione ginocchio ≤ 90°
