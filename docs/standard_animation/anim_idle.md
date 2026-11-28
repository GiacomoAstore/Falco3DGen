# anim_idle.md: Idle (respiro, fermo in piedi)

## Parametri
| Voce | Valore |
|---|---|
| FPS | 24 |
| Durata | 120 frame (5 s), key 0 = key 120 |
| Loop | sì |
| Root | in place, nessun root motion |
| Piedi | **bloccati a terra** (IK_Foot fissi, nessuno scivolamento) |

## Pose chiave
| Frame | Fase | Chest (flessione) | Spalle (su/giù) | Head (flessione) | Hips shift laterale | Hips Z |
|---|---|---|---|---|---|---|
| 0 | fine espirazione | +1.0° | 0 cm | 0° | 0 cm | 0 |
| 30 | inspirazione piena | -1.5° | +0.6 cm | -1° | +0.5 cm (sx) | +0.4 cm |
| 60 | espirazione | +1.0° | 0 cm | +0.5° | +1.5 cm (sx) | 0 |
| 90 | inspirazione piena | -1.5° | +0.6 cm | -1° | -0.5 cm (dx) | +0.4 cm |
| 120 | = frame 0 | | | | | |

Il respiro è un'onda a periodo 60 frame (2 respiri ogni 120 frame). Il cambio di peso ha periodo 120.

## Bone attivi e ampiezze
| Bone | Movimento | Ampiezza |
|---|---|---|
| Hips | spostamento laterale + rollio | ±1.5 cm / ±1.5° |
| Spine, Chest | micro-flessione | ±0.5° |
| Chest | flessione per respiro | ±1.5° |
| LeftShoulder / RightShoulder | sollevamento col respiro | ±0.5 cm, sfasati di 4 frame dopo Chest |
| UpperArm | oscillazione passiva | ±1° (ritardo 6 frame rispetto alle spalle) |
| LowerArm | flessione riposo | 15°-20° costante, ±1° |
| Hand | rilassata, polso 0° | dita flesse 10°-20° (curva naturale) |
| Head | micro-movimenti | ±1° pitch, ±2° yaw lento (periodo 120) |
| LowerLeg (ginocchio di appoggio) | flessione | 3°-5°; il ginocchio libero 8°-10° |
| Foot | fermi | 0° |

## Distribuzione del peso
- Gamba d'appoggio: anca +2° adduzione, ginocchio 3°
- Gamba libera: ginocchio 10°, punta del piede leggermente ruotata verso l'esterno 10°

## Regole
1. Nessun movimento superiore alle ampiezze: l'idle deve essere appena percepibile.
2. Il movimento di Head ritarda di 3-4 frame quello di Chest (overlap).
3. Mani e braccia non devono penetrare le cosce o il bacino.

## Controlli
- Frame 0 == frame 120 (tutti i bone)
- Velocità massima di qualunque bone < 8°/s
- Piedi: posizione mondo invariata per tutti i frame (tolleranza 0.5 cm)
