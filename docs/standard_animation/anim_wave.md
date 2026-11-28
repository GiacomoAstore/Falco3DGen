# anim_wave.md: Saluto con la mano (braccio destro; per il sinistro specchiare)

## Parametri
| Voce | Valore |
|---|---|
| FPS | 24 |
| Durata | 60 frame |
| Loop | no (parte e finisce in idle) |
| Root | in place, piedi bloccati |
| Fasi | sollevamento 0-12, saluto 12-48 (3 oscillazioni da 12 frame), abbassamento 48-60 |

## Pose del braccio destro
| Frame | Fase | UpperArm: flessione | UpperArm: abduzione | UpperArm: rotaz. est. | LowerArm | Hand (polso) | Dita |
|---|---|---|---|---|---|---|---|
| 0 | Idle | 5° | 8° | 0° | 18° | 0° | rilassate 15° |
| 6 | Sollevamento | 40° | 60° | -10° | 70° | 0° | aprendosi |
| 12 | Posa del saluto | 60° | 95° | -25° | 100° | 0° | **aperte** (MCP 5°) |
| 18 | Oscillazione verso fuori | 60° | 95° | -45° | 100° | -15° (ulnare) | aperte |
| 24 | Oscillazione verso dentro | 60° | 95° | -5° | 100° | +15° (radiale) | aperte |
| 30 | = frame 18 | | | | | | |
| 36 | = frame 24 | | | | | | |
| 42 | = frame 18 | | | | | | |
| 48 | = frame 12 (torna alla posa) | | | | | | |
| 54 | Abbassamento | 30° | 40° | -10° | 60° | 0° | rilassate |
| 60 | Idle | 5° | 8° | 0° | 18° | 0° | rilassate 15° |

L'oscillazione è un movimento della rotazione esterna/interna di UpperArm (±20° attorno a -25°), con avambraccio che pivota. Periodo: **12 frame**, circa 2 Hz.

## Dettagli
- Polso: segue la rotazione con **2 frame di ritardo** e ampiezza ±15° (follow-through)
- Avambraccio: supinazione 30° (palmo verso la persona che si saluta)
- Spalla destra (clavicola): sollevata di 5-8° quando il braccio è sopra i 60° di abduzione
- Dita: leggera apertura a ventaglio (abduzione ±8°), pollice a 20°
- Tronco: inclinazione 3° verso sinistra per bilanciare
- Head: rotazione 10° verso il destinatario, ritorna al frame 54; leggero cenno -3° all'inizio del saluto
- Braccio sinistro: resta in idle (piccolo sfasamento ±1°)

## Regole
1. Il gomito non scende sotto l'altezza della spalla - 10 cm durante il saluto.
2. La mano non attraversa la testa: distanza minima mano-testa 10 cm.
3. Nessuna iperestensione di gomito.
4. Tutti i bone non elencati restano in idle.

## Controlli
- Frame 0 e frame 60 uguali all'Idle (tolleranza 2°)
- Ampiezza oscillazione UpperArm rotazione esterna tra -45° e -5° ±3°
- 3 cicli completi nei frame 12-48
