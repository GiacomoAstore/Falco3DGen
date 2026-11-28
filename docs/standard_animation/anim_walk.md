# anim_walk.md: Camminata

## Parametri
| Voce | Valore |
|---|---|
| FPS | 24 |
| Durata del ciclo | 24 frame (1 s = 2 passi, cadenza 120 passi/min), key 24 = key 0 |
| Loop | sì |
| Velocità | 1.44 m/s (H = 1.80 m) |
| Lunghezza passo | 0.72 m (stride 1.44 m) |
| Root | versione **in place** + versione **root motion** (Root avanza di 1.44 m in 24 frame, verso -Y) |

Scalatura per altezza diversa: stride = 0.8 H, velocità = 0.8 H m/s.

## Gamba destra (la sinistra è identica **sfasata di 12 frame**)
| Frame | Fase | Anca R | Ginocchio R | Caviglia R | Appoggio |
|---|---|---|---|---|---|
| 0 | Contact (tallone) | +30° | 5° | 0° | tallone |
| 3 | Down (carico) | +20° | 18° | -5° | piede piatto |
| 6 | Passing (appoggio centrale) | 0° | 5° | +5° | piede piatto |
| 9 | Heel rise | -10° | 5° | +10° (poi plantare) | avampiede |
| 12 | Toe-off | -12° | 35° | -15° | punta (stacca) |
| 15 | Initial swing | +15° | 60° | -5° | aria |
| 18 | Mid swing | +25° | 30° | 0° | aria |
| 21 | Terminal swing | +28° | 12° | 0° | aria |
| 24 | = frame 0 | | | | |

Caviglia: tallone che tocca → piede che si abbassa a piatto in 3 frame (frame 0→3) senza scatto.
Piede: **rollio tallone-punta** con `Foot` + `Toes` (Toes obbligatori, vedi `skeleton.md`). `Foot`: dorsiflessione +10° al frame 0, piatto al 6, plantarflessione -15° al 12. `Toes` (R): 0° fino al frame 8, +30° (estensione dorsale) al frame 12, 0° al frame 18; la punta resta ≥ 3 cm da terra in swing.
Fallback (solo se `Toes` è ancora assente e il gate L1 è stato esplicitamente concesso dall'utente): rollio solo con `Foot`.

## Bacino (Hips)
| Frame | Z (cm, rispetto a quota statica) | Spostamento laterale | Yaw | Roll (rollio) |
|---|---|---|---|---|
| 0 | -2.0 | 0 → verso R | +5° | 0° |
| 3 | -4.0 (punto più basso) | +2 cm verso R | +3° | -3° (cade lato libero) |
| 6 | 0.0 (punto più alto) | +3 cm verso R (max) | 0° | -4° |
| 9 | -2.0 | +1.5 cm | -3° | -2° |
| 12 | -2.0 | 0 → verso L | -5° | 0° |
| 18 | 0.0 | +3 cm verso L | 0° | +4° |
Z ha periodo 12 frame (2 oscillazioni per ciclo, ampiezza picco-picco 4 cm). Spostamento laterale e roll hanno periodo 24.

## Tronco
| Bone | Movimento | Ampiezza |
|---|---|---|
| Spine/Chest | controrotazione rispetto al bacino | totale ∓8° (spalle opposte al bacino: frame 0 spalle -8°, frame 12 +8°) |
| Spine | inclinazione in avanti costante | 3° (tutta su `Spine`) |
| Head | stabile, guarda avanti (compensa il tronco) | ±1° |

## Braccia (opposte alle gambe)
| Frame | Spalla R (flessione) | Gomito R | Spalla L | Gomito L |
|---|---|---|---|---|
| 0 | -20° | 20° | +20° | 35° |
| 6 | 0° | 27° | 0° | 27° |
| 12 | +20° | 35° | -20° | 20° |
| 18 | 0° | 27° | 0° | 27° |
- Mani rilassate: dita flesse 10-20°, polso ±5°
- Braccia: lieve abduzione costante 5° (non incollate al corpo)
- Ritardo di 2 frame di LowerArm e Hand rispetto ad UpperArm

## Regole
1. **Nessuno scivolamento del piede**: in versione root motion il piede in appoggio ha velocità mondo ~0 (foot sliding ≤ 15 mm sul ciclo, metrica `compute_world_space_foot_sliding`).
2. Ginocchio ≥ 0° in ogni frame.
3. Tallone ≥ Z 0, mai sotto il suolo; piede in swing: punta ≥ 3 cm da terra.
4. I due passi devono essere simmetrici (sinistra = destra con 12 frame di sfasamento).

## Controlli
- Frame 0 == frame 24
- Gamba L al frame f == gamba R al frame (f+12)
- Penetrazione suolo: **0 frame** con Z < -2.0 mm
- Loop: errore ≤ 0.5° (rotazioni), ≤ 1.0 mm (root/piedi)
