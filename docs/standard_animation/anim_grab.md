# anim_grab.md: Afferrare un oggetto

Animazione **parametrica**: dipende dalla posizione dell'oggetto. Si crea con IK sulla mano (`IK_Hand`) e si bakea in FK.

## Parametri
| Voce | Valore |
|---|---|
| FPS | 24 |
| Durata | 60 frame |
| Loop | no |
| Mano | destra (specchiare per la sinistra) |
| Oggetto di riferimento | sfera/cilindro Ø 6-8 cm, peso < 1 kg |
| Raggio utile | 0.35 - 0.65 × H dal petto (0.63-1.17 m per H = 1.80 m) |

## Fasi
| Frame | Fase | Descrizione |
|---|---|---|
| 0 | Idle | posa idle |
| 6 | Orientamento | Head e Chest ruotano verso l'oggetto (yaw fino a 25°), sguardo sull'oggetto, **occhi prima del braccio** |
| 12 | Inizio raggio | spalla si solleva, braccio parte, mano ancora rilassata |
| 24 | **Pre-shape + arrivo** | mano a 5 cm dall'oggetto, dita a forma d'apertura (vedi sotto) |
| 28 | **Contatto** | mano tocca l'oggetto, velocità ≈ 0 |
| 32 | Chiusura | le dita si chiudono sulla superficie |
| 36 | Presa | dita ferme, forza stabile, 2 frame di hold |
| 42 | Sollevamento | mano + oggetto salgono di 15-20 cm |
| 60 | Ritorno | braccio verso il corpo, oggetto davanti al petto, tronco di nuovo dritto |

## Angoli (altezza oggetto ~ petto/ombelico)
| Bone | Frame 0 | Frame 24 (pre-shape) | Frame 36 (presa) | Frame 60 |
|---|---|---|---|---|
| UpperArm (flessione) | 5° | 75° | 75° | 40° |
| UpperArm (abduzione) | 8° | 15° | 15° | 10° |
| LowerArm (gomito) | 18° | 40°-70° (dipende dalla distanza) | = | 90° |
| Hand (polso, flex/ext) | 0° | -10° | -10° | -5° |
| Spine + Chest (yaw) | 0° | 10° | 10° | 0° |
| Spine (flessione) | 0° | 8° | 8° | 2° |
Con un oggetto più lontano: LowerArm si estende (gomito 30°), Spine flette fino a 15°.

## Mano
| Fase | MCP | PIP | DIP | Pollice (1/2/3) |
|---|---|---|---|---|
| Rilassata (frame 0) | 15° | 20° | 10° | 10°/15°/10° |
| Pre-shape (frame 24) | 10° | 15° | 8° | abdotto 30°, 15°/10°/0° |
| Presa su Ø 7 cm (frame 36) | 45° | 60° | 35° | 35°/40°/35° (oppone alle altre dita) |
- Le dita arrivano in ordine: **pollice e indice per primi, mignolo per ultimo** (sfasamento di 1 frame ciascuno)
- Il pollice si oppone all'indice e al medio
- Nessuna falange attraversa l'oggetto (penetrazione < 3 mm)

## Varianti per altezza
| Altezza oggetto | Corpo | Modifiche |
|---|---|---|
| Sopra la testa (> 1.5 × spalla) | UpperArm 150°, abduzione 20° | Talloni quasi sollevati (Foot -20°), spine estesa -5° |
| Altezza petto (default) | tabella sopra | |
| Altezza anca | UpperArm 40°, gomito 30° | Spine 15° |
| A terra (< 0.3 m) | **accucciarsi**, anca +80°, ginocchio +95°, caviglia +25° | Spine 30°, mano a 5 cm dal suolo, piedi fermi |
- **Mai** piegare la schiena oltre 45° totale: sopra, usare ginocchia.
- Il bilanciamento: Hips si sposta all'indietro di ~10 cm quando Spine flette oltre 20°.

## Overlap e tempi
- Spalla → gomito → polso → dita: ritardi di 2 frame ciascuno
- Ease-in/ease-out sul raggio, scatto veloce all'inizio, decelerazione verso l'oggetto (la velocità cala negli ultimi 6 frame)

## Regole
1. La mano **arriva** all'oggetto, non l'oggetto alla mano: il bone parente dell'oggetto cambia da World a `LeftHand/RightHand` al frame 36.
2. Piedi fermi (stessa posizione mondo) in tutta l'animazione.
3. Gomito ≥ 0° e dentro limiti, spalla dentro limiti.
4. L'oggetto non attraversa il corpo.

## Controlli
- Distanza centro mano - oggetto al frame 28 ≤ 3 cm
- Piedi: posizione mondo costante (tolleranza 0.5 cm; durante la presa i piedi non sono in foot sliding, ≤ 15 mm)
- Frame 0 pose == Idle frame 0
