# 11. Limiti Noti, Debito Tecnico e Rischi di Sistema
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Catalogo Sistematico dei Bug Noti e Stato di Risoluzione

### Bug 1: Inversione dell'Asse Frontale (+Y vs -Y)
- **Descrizione**: La pipeline Neurale (MoGe-2 + Trellis DiT) genera mesh dove il volto del soggetto è orientato lungo il semiasse positivo $+Y$, mentre lo script di rig e le convenzioni di esportazione assumono che il fronte guardi verso $-Y$ ([ADR-05](file:///c:/Users/Utente/Downloads/Pixal3D/docs/plans/rigging-v2.md#L60)).
- **Stato**: **RISOLTO** per il rigger con il passaggio delle coordinate tridimensionali calcolate sub-voxel da `RiggingEngineV2` (`--joints_json`), che orienta ciascun osso esattamente in accordo con la geometria reale della mesh.

### Bug 2: Cross-Bleeding dei Pesi su Arti Flessi
- **Descrizione**: Quando il soggetto presentava braccia flesse (es. mano sul fianco), il rigger legacy assegnava pesi significativi dei vertici del torace alle ossa dell'avambraccio.
- **Stato**: **RISOLTO** tramite mascheratura Zero-Bleed in `assign_analytical_weights()` ([blender_rig_pipeline.py:340](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py#L340)): i vertici appartenenti al cilindro centrale del busto sono schermati da qualsiasi influenza delle ossa delle braccia.

### Bug 3: Accumulo Incontrollato di Cache su Disco e Memoria VRAM
- **Descrizione**: L'elaborazione di più sessioni produceva decine di file di rendering e cartelle temporanee `rig_*` che saturavano il disco del container e frammentavano la memoria CUDA.
- **Stato**: **RISOLTO** tramite `purge_system_cache()` in `app.py`, endpoint `POST /api/clean_cache`, `GET /api/cache_status` e pulsante dedicato `#btn-clear-cache` nell'interfaccia utente.

### Bug 4: Blocco Text-to-Image su Crediti HuggingFace Esauriti (HTTP 402)
- **Descrizione**: La richiesta di generazione immagine da prompt testuale ricadeva su un endpoint HF Inference a pagamento richiedente crediti di calcolo.
- **Stato**: **RISOLTO** tramite catena multi-provider gratuita (Pollinations Flux, Turbo, Default) con gestione difensiva del cooldown e auto-retry su rate limit.

---

## 2. Valori Hardcoded Critici nel Codice

| File e Riga | Valore Hardcoded | Significato / Scopo | Rischio / Impatto Tecnico |
| :--- | :--- | :--- | :--- |
| [blender_rig_pipeline.py:163-166](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py#L163) | `shoulder_x = 0.11*h .. 0.20*h`<br>`hand_z = 0.52*h`, `hand_y = 0.0` | Proporzioni fisse dell'arto superiore | Assume che la mano si trovi sempre ad altezza bacino ($0.52 H$) e a $Y=0$. Fallisce se il braccio è sollevato o proteso in avanti. |
| [blender_rig_pipeline.py:203-211](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/utils/blender_rig_pipeline.py#L203) | `Hips: 0.50*h`, `Spine: 0.56*h`<br>`Chest: 0.67*h`, `Neck: 0.77*h`, `Head: 0.82*h` | Quote Z della colonna vertebrale | Calcolate come frazioni percentuali fisse dell'altezza totale. Su personaggi nani, cartoon o con gambe corte, `Hips` viene posizionato a metà busto. |
| [pixal3d/rigging/config.py:18](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/rigging/config.py#L18) | `VOXEL_GRID_RESOLUTION = 44` | Dimensione griglia volumetrica EDT | Griglia fissa $44^3$. Su dettagli fini (dita, orecchie sottili) la risoluzione è insufficiente e produce collasso del curve skeleton. |
| [app.py:512-520](file:///c:/Users/Utente/Downloads/Pixal3D/app.py#L512) | `os.path.join(TMP_DIR, glb_ref)` | Risoluzione percorso file GLB | Concatenazione diretta di parametri utente senza verifica di path traversal (vedi sezione Sicurezza). |
| [index.html:59](file:///c:/Users/Utente/Downloads/Pixal3D/index.html#L59) | `width: 380px;` | Larghezza fissa della sidebar | Nessuna media query per schermi tablet o schermi verticali. |

---

## 3. Censimento di TODO, FIXME e HACK nel Codice

Ricerca eseguita nell'intero repository (`Select-String -Pattern 'TODO|FIXME|HACK'`):

1. **[pixal3d/pipelines/trellis2_image_to_3d.py:104](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/pipelines/trellis2_image_to_3d.py#L104)**:
   ```python
   # HACK: Replace dinov3 model source with camenduru mirror
   ```
   *Nota*: Dimostra che il modello DINOv3 non è ottenuto dal repository ufficiale Meta bensì da un mirror non verificato di terze parti (`camenduru/dinov3-vitl16-pretrain-lvd1689m`).
2. **[pixal3d/renderers/pbr_mesh_renderer.py:461](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/renderers/pbr_mesh_renderer.py#L461)**:
   ```python
   #TODO
   ```
   *Nota*: Commento TODO vuoto lasciato nella logica di rendering PBR del rasterizzatore differenziabile.
3. **[pixal3d/trainers/basic.py:451](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/trainers/basic.py#L451)** e **[riga 469](file:///c:/Users/Utente/Downloads/Pixal3D/pixal3d/trainers/basic.py#L469)**:
   ```python
   # cross_attn.xxx -> cross_attn.cross_attn_block.xxx (for ProjectAttention wrapper)
   # Try remapping: cross_attn.xxx -> cross_attn.cross_attn_block.xxx
   ```
   *Nota*: Remapping dei nomi dei layer di attenzione per caricare pesi di checkpoint eterogenei.

---

## 4. Fragilità Infrastrutturali, Rischi Hardware e Sicurezza

### A. Dipendenza Fragile su Blackwell (`sm_120`)
- L'ambiente Docker installa wheel precompilati da release GitHub non ufficiali (`https://github.com/LDYang694/Storages/releases/...` in `Dockerfile:38-46`).
- Se tali URL diventano irraggiungibili o la release viene cancellata su GitHub, la build del container Docker fallirà irreparabilmente, poiché i pacchetti non esistono su PyPI né nei repository standard NVIDIA.

### B. Saturazione dello Storage Temporaneo (`/app/tmp`)
- Ogni generazione produce file multipli: immagini matted (`preprocessed_*.png`), file JSON di progress, mesh intermedie e render GLB.
- Non esiste alcun meccanismo di garbage collection, pulizia temporizzata o limite di quota su disco. La cartella `/app/tmp` cresce indefinitamente fino all'esaurimento dello spazio disco dell'host.

### C. Rischi di Sicurezza (Path Traversal ed Egress Rete)
- **Path Traversal**: Negli endpoint `/api/rig_animate_export` ([app.py:554](file:///c:/Users/Utente/Downloads/Pixal3D/app.py#L554)), il parametro `glb_path` o `image_path` viene passato direttamente a `os.path.join(TMP_DIR, glb_path)`. Un attaccante potrebbe passare stringhe relative (`../../etc/...`) per manipolare o leggere file arbitrari nel container.
- **Esecuzione come Root**: Il container Docker esegue tutti i processi (incluso il server web accessibile dall'esterno) come utente `root` (`UID 0`), privo di un utente dedicato non privilegiato.
- **Egress Rete Silenzioso**: Il server esegue chiamate esterne verso l'hub di HuggingFace per verificare e aggiornare i metadati dei modelli se la cache locale non è rigidamente bloccata in modalità offline (`HF_HUB_OFFLINE=1`).
