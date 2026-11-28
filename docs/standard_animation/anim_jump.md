# anim_jump.md: Salto verticale

## Parametri
| Voce | Valore |
|---|---|
| FPS | 24 |
| Durata | 40 frame |
| Loop | **no** (inizia e finisce in idle: frame 0 e 40 con la pose di idle) |
| Altezza di salto | 0.50 m (si scala con H) |
| Tempo di volo | 15 frame (0.62 s) tra stacco e atterraggio |
| Root | Hips Z animata; XY fermi |

## Fasi
| Frame | Fase | Anca | Ginocchio | Caviglia | Spine (flessione) | Spalla (braccia) | Hips Z (cm) |
|---|---|---|---|---|---|---|---|
| 0 | Posa iniziale | 0° | 3° | 0° | 0° | 0° | 0 |
| 4 | Anticipazione (discesa) | 40° | 55° | +15° | 15° | -30° (indietro) | -12 |
| 8 | Massima flessione | 70° | 95° | +25° | 25° | -45° | -25 |
| 10 | Spinta | 35° | 50° | -10° | 12° | 0° | -10 |
| 12 | **Stacco** (estensione completa) | 0° | 5° | -45° | 0° | +130° (avanti-su) | 0 (quota di stacco) |
| 15 | Salita | 10° | 20° | -35° | 3° | +150° | +33 |
| 19.5 | **Apice** | 25° | 40° | -10° | 5° | +120° | +50 |
| 24 | Discesa | 20° | 25° | 0° | 3° | +80° | +30 |
| 27 | **Atterraggio** (contatto) | 15° | 15° | -15° (punte prima) | 5° | +40° | 0 |
| 31 | Massimo assorbimento | 80° | 100° | +25° | 28° | -20° | -22 |
| 36 | Risalita | 30° | 40° | +5° | 10° | 0° | -8 |
| 40 | Posa finale = idle | 0° | 3° | 0° | 0° | 0° | 0 |

## Traiettoria di Hips Z nel volo (frame 12 → 27)
`Z(f) = 50 cm × (1 - ((f - 19.5) / 7.5)²)`  (parabola, zero a f=12 e f=27, massimo 50 cm a f=19.5)
Gli altri bone seguono le pose; il picco deve combaciare con la parabola.

## Dettagli
- `Toes`: frame 8 (massima flessione) +20°; stacco (12) -30° (flessione plantare, spinta con l'avampiede); apice (19.5) -20°; atterraggio (27) 0°, **contatto prima con `Toes`/avampiede**; assorbimento (31) +25°
- Ginocchia: durante l'anticipazione puntano nella direzione dei piedi (nessun valgismo > 5°)
- Braccia: dal frame 4 al frame 8 vanno indietro, dal 8 al 12 oscillano avanti-su, dal 15 al 24 si abbassano
- Head: guarda avanti, ±3° pitch
- In volo: piedi paralleli, a 5-10 cm l'uno dall'altro
- Atterraggio: **assorbimento obbligatorio**, mai atterrare con ginocchia dritte
- Overlap: Hand e LowerArm in ritardo di 2 frame rispetto ad UpperArm

## Regole
1. Z piede ≥ 0 sempre. Al frame 12 e al frame 27 il piede è esattamente al suolo.
2. Le braccia non attraversano la testa.
3. Il bacino non scende sotto -28 cm.

## Controlli
- Frame 0 pose == Idle frame 0 (tolleranza 2°)
- Hips Z massima = 0.50 m ±0.02 al frame 19-20
- Ginocchio ≥ 0° in tutti i frame
