# standard_animation: indice e regole globali

Standard per scheletro e animazioni di personaggi umanoidi generati da immagine, **allineato a Falco3DGen** (nomi bone Mecanim, Z ∈ [0, 1.80 m], -Y forward).
**Leggere per primo `layers.md`** (strati, gate, risparmio token), poi `software_context.md`.
Il formato è **tecnico e numerico**. Se un valore manca, l'agente NON lo inventa: usa il valore di questo standard o segnala il problema.

## Ordine di lavoro (obbligatorio): strato per strato
Dettagli, gate e budget di token in **`layers.md`**.
| Strato | File da leggere | Esito |
|---|---|---|
| L0 | `software_context.md` | contesto |
| L1-L2 | `skeleton.md`, solo se serve `missing_bones.md` | 21 ossa presenti o riparate |
| L3 | `validation.md` livello 1 | rig integro, altrimenti **STOP** |
| L4 | `validation.md` (mappa assi) | assi mappati |
| L5 | `joint_limits.md` + una scheda `anim_*.md` per volta | clip PASS |
| L6 | `validation.md` livello 3 | collaudo UI + export |

**Non animare mai su un rig difettoso**: se un gate fallisce, riferire in una riga e fermarsi.

## Convenzioni globali
| Voce | Valore |
|---|---|
| Unità | metri, scala 1.0, rotazioni in gradi nei documenti |
| Assi Blender | Z su, il personaggio guarda verso **-Y**, sua sinistra = **+X** (identico a ADR-05 di Falco3DGen) |
| Assi export FBX | Forward `-Z`, Up `Y`, Apply Scalings `FBX Units Scale`, applicare Transform prima |
| Altezza di riferimento H | **1.80 m** (la pipeline normalizza Z ∈ [0, 1.80 m]; tutto è espresso anche come frazione di H) |
| FPS | 24 (modificabile solo scalando i frame) |
| Frame | numerati da 0 nei documenti |
| Rotazioni nei keyframe | quaternioni; nei documenti angoli anatomici |
| Interpolazione | Bezier per le pose, Linear solo per rotazioni continue (ruote, ecc.) |
| Nomi bone | Mecanim, quelli di `skeleton.md` (`Hips, Spine, Chest, LeftUpperArm, LeftLowerArm, LeftUpperLeg, LeftLowerLeg, ...`), sensibili alle maiuscole, **niente rinominare** |

## Convenzione degli angoli anatomici
- **Flessione = +**, estensione = -
- Anca/spalla: flessione + = arto in avanti
- Caviglia: dorsiflessione + = punta verso lo stinco
- Abduzione + = arto che si allontana dalla linea mediana
- Rotazione interna + = punta/pollice verso la linea mediana
- Rotazione del tronco/bacino (yaw): + = verso sinistra del personaggio

Il mapping tra angoli anatomici e assi locali dei bone dipende dal rig: va determinato **una volta** con il test in `validation.md` (sezione "Mappa assi") e scritto in fondo a `skeleton.md`.

## Regole per l'agente
00. Leggi un solo file per strato, output di verifica max 10 righe, report `L<n> PASS|FAIL|STOP | valore | azione`, max 2 tentativi per strato.
0. Rispettare le **8 regole** di `GEMINI.md` (vedi `software_context.md`): analisi → piano → esecuzione → verifica, causa radice prima di ogni fix, export solo in `exports/`, solo `main`, collaudo finale da Web UI, **zero falsi verdi** (PASS solo con `rig_integrity` + ispezione visiva), **override trasparenti**, nessun indice hardcoded.
1. Pose chiave prima, interpolazione dopo; mai keyframe su ogni frame.
2. Nessun bone fuori dai limiti di `joint_limits.md`.
3. Nessun piede sotto Z = 0 in nessun frame; durante l'appoggio il piede non scivola.
4. Loop: il frame N è identico al frame 0 (si crea il key N, ma l'export usa 0..N-1).
5. Se un'animazione esiste già (le 8 clip BVH del progetto, Mixamo, libreria), fare **retargeting** invece di crearla da zero, poi calibrare le ampiezze con le schede.
6. Se la mesh ha proporzioni anomale (testa grande, gambe corte), adattare le ampiezze in proporzione alle lunghezze dei segmenti, non cambiare gli angoli limite.
