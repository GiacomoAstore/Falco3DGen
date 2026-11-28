# anim_run.md: Corsa

## Parametri
| Voce | Valore |
|---|---|
| FPS | 24 |
| Durata del ciclo | 16 frame (0.67 s = 2 passi, ~180 passi/min), key 16 = key 0 |
| Loop | sì |
| Velocità | 3.6 m/s (H = 1.80 m, = 2.0 H/s) |
| Lunghezza stride | 2.40 m (passo 1.20 m) |
| Root | in place + root motion (-Y) |
| Fase di volo | sì, ~2 frame per passo (frame 6-8 e 14-16) |

## Gamba destra (la sinistra è sfasata di 8 frame)
| Frame | Fase | Anca R | Ginocchio R | Caviglia R | Appoggio |
|---|---|---|---|---|---|
| 0 | Contact | +35° | 20° | +5° | metatarso/tallone |
| 2 | Assorbimento | +20° | 40° | +10° | piede |
| 4 | Appoggio centrale | 0° | 30° | +10° | piede |
| 6 | Toe-off | -15° | 20° | -25° | punta |
| 8 | Inizio volo | -10° | 55° | -20° | aria |
| 10 | Recupero (tallone alto) | +10° | 100° | -5° | aria |
| 12 | Avanzamento | +45° | 90° | 0° | aria |
| 14 | Estensione | +50° | 45° | +5° | aria |
| 16 | = frame 0 | | | | |

## Piede (Toes)
- Contatto (0): `Toes` 0°; appoggio centrale (4): 0°
- Stacco (6): `Toes` +40° (estensione dorsale) con `Foot` -25°
- Volo e swing (8-14): `Toes` 0° → -10°, punta ≥ 3 cm da terra

## Bacino
| Frame | Z (cm) | Note |
|---|---|---|
| 0 | -4 | contatto |
| 2 | -7 | |
| 4 | -5 | |
| 6 | -1 | |
| 7 | 0 | picco di volo |
| 8 | -4 | contatto opposto |
Periodo 8 frame. Ampiezza picco-picco 7-8 cm. Yaw ±7°, roll ±3°, spostamento laterale ±1.5 cm.

## Tronco e testa
- Inclinazione in avanti: **8°-12°**, distribuita su Spine (5°), Chest (6°)
- Controrotazione spalle ∓12° rispetto al bacino
- Head stabile, sguardo avanti, inclinazione compensata -5°

## Braccia (opposte alle gambe)
| Frame | Spalla R | Gomito R | Spalla L | Gomito L |
|---|---|---|---|---|
| 0 | -45° | 90° | +40° | 100° |
| 4 | 0° | 90° | 0° | 90° |
| 8 | +40° | 100° | -45° | 90° |
| 12 | 0° | 90° | 0° | 90° |
- Gomiti sempre **tra 75° e 110°**
- Mani chiuse a pugno morbido: MCP 40°, PIP 60°, DIP 30°
- Le mani non attraversano il centro del corpo oltre 5 cm

## Regole
1. Frame di volo: nessun piede a contatto (Z piede > 2 cm) per almeno 1 frame per passo.
2. Ginocchio ≥ 0°; ginocchio massimo 100° in swing.
3. Niente scivolamento del piede in appoggio.
4. Transizione walk↔run: stessa fase al frame 0 (contatto R), per permettere il blend.

## Controlli
- Frame 0 == frame 16
- Gamba L al frame f == gamba R al frame (f+8)
- Almeno 2 frame di volo per ciclo
