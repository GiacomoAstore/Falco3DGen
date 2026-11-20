# 01. Sintesi Esecutiva dello Stato di Falco3DGen
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Cos'è il Prodotto
Falco3DGen (denominato internamente anche Falco3DGen) è un'applicazione web e pipeline di intelligenza artificiale generativa per la creazione di asset 3D testurizzati a partire da immagini singole o descrizioni testuali, con funzionalità integrate di auto-rigging ed esportazione verso software 3D (Blender) e motori di gioco (Unity). Basato su modelli di Rectified Flow Transformers derivati dall'architettura Trellis/Falco3DGen con condizionamento visivo multi-risoluzione (DINOv3) e stima di profondità/camera monouso (MoGe-2), il sistema è incapsulato in un container Docker ottimizzato per GPU Blackwell (NVIDIA RTX 5070 Ti) ed espone un'interfaccia utente web con viewport interattivo in 3D PBR (`<model-viewer>`).

## 2. Cosa Funziona End-to-End Oggi (Verificato)
1. **Container & Stack Runtime**: Container Docker basato su Ubuntu 24.04 con PyTorch 2.11.0+cu130, wheel custom compilate per `sm_120`, Blender 4.0.2 headless e backend API FastAPI/Gradio (`http://localhost:7860`).
2. **Text-to-Image Locale**: Endpoint `/api/text_to_image` genera immagini 2D 512x512 via pipeline diffusa interna salvando il file in `/app/tmp` e visualizzandolo nell'interfaccia web.
3. **Generazione Mesh 3D da Immagine**: La catena MoGe-2 -> Sparse DiT -> Shape SLAT (512/1024) -> Texture SLAT produce mesh GLB con texture estraibili tramite Marching Cubes / FlexiCubes (`app.py:820`).
4. **Ispezione Interattiva 3D**: La Web UI carica i file `.glb` direttamente in `<model-viewer>` con orbita 360°, zoom, wireframe toggle e illuminazione di default.
5. **Rigging Legacy su Pose Canoniche Umanoidi**: Lo script `Falco3DGen/utils/blender_rig_pipeline.py` genera un'armatura a 19 ossa per mesh bipedi simmetriche in T-pose ed esporta `.glb`, `.blend` e `.fbx`.
6. **Classificazione Categoria & Branche di Rigging**: Il modulo `Falco3DGen/rigging/riggability_checker.py` classifica correttamente al 100% (15/15 tuning set, 4/4 held-out set) le mesh tra umanoidi canonici, dinamici, quadrupedi, oggetti rigidi e casi ambigui (`test_branch_classification.py`).
7. **Stima Sub-Voxel Joint Umanoidi (Fase 2a congelata)**: L'algoritmo nativo su Scipy/Trimesh calcola le 19 coordinate 3D dei giunti Mecanim garantendo invarianza a rotazione, scala e mirroring con joint clampati internamente al volume (`test_metamorphic.py`).

## 3. Cosa NON Funziona Oggi
1. **Skinning Umanoide v2 Assente**: La Fase 2a ha calcolato solo le posizioni dei giunti. Non esiste codice di pesatura vertici/skinning nel modulo v2: la Fase 3 non è implementata (`Falco3DGen/rigging/` non genera armature né deforma mesh).
2. **Skinning Legacy Distorcente su Pose Dinamiche**: Il rigger legacy applica heat weighting automatico di Blender senza preservazione di volume; su braccia piegate o mani sui fianchi genera cross-bleeding dei pesi arto-torace fino al 34% (`test_rigging_metrics.py`).
3. **Rigging Animali e Creature Non Implementato**: ADR-02 prevede UniRig per quadrupedi e creature, ma UniRig non è integrato né installato. Gli animali vengono identificati come non-umanoidi e scartati o esportati senza scheletro.
4. **Inversione Asse Y/Frontale su Mesh Generate**: Le mesh generate da vista singola (es. `real_fixture_paperino.glb`) risultano orientate verso $+Y$ anziché $-Y$, mentre il sistema di convenzioni ADR-03 assume che il fronte guardi verso $-Y$, causando l'inversione di braccio destro e sinistro.
5. **Generazione Multi-View e Line-Art Parziali nella UI**: L'upload di viste multiple (destra, sinistra, retro) e il detector di line-art non sono agganciati a una pipeline provata end-to-end senza errori di VRAM.

## 4. I 10 Rischi Primari (in ordine di gravità decrescente)
1. **Legale / Commerciale (DINOv3 & RMBG-2.0)**: DINOv3 (`dinov3-vitl16-pretrain-lvd1689m`) e RMBG-2.0 hanno licenze restrittive o non commerciali per l'uso in contesti produttivi/SaaS.
2. **Architetturale Blackwell (sm_120)**: Dipendenza critica da wheel PyTorch 2.11 e C++/CUDA precompilate privatamente per Blackwell; qualsiasi aggiornamento di libreria esterna (es. `spconv`, `torch-scatter`) fallisce o richiede ricompilazione manuale complessa.
3. **Rigging Dinamico Unity Mecanim**: Assenza di normalizzazione della posa a T-pose canonica; un rig dinamico esportato in bind-pose asimmetrica causa distorsioni inaccettabili sulle animazioni Humanoid di Unity.
4. **Saturazione VRAM su Batch/Concorrenza**: L'istanza alloca fino a 14 GB su 16 GB disponibili in modalità standard; due richieste concorrenti o un input ad alta risoluzione causano CUDA Out-of-Memory (OOM).
5. **Nessun Isolamento Multi-Utente**: Directory temporanee condivise (`/app/tmp`, `/app/exports`) senza gestione di quote, pulizia automatica o autenticazione di sessione.
6. **Blender Headless via Sottoprocesso**: L'invocazione di Blender da terminale per ogni operazione di rig aggiunge latenza (3-6s), overhead di disco e potenziale instabilità per processi orfani.
7. **Assenza di Skinning Geodetico / Difensivo**: Mancanza di un motore di skinning bounded biharmonic weight o vocale che impedisca il sanguinamento delle influenze tra arti contigui.
8. **Fragilità dei File Blend/FBX Esportati**: FBX esportati con materiali PBR grezzi non interpretano correttamente normal map DirectX/OpenGL o canali alpha in Unity/Unreal.
9. **Mancanza di Test End-to-End Automatizzati in CI**: I test algoritmici girano su fixture fisse; non esistono test CI end-to-end che coprano la generazione da prompt fino all'export FBX.
10. **Sicurezza & Egress Rete**: Assenza di validazione sugli input stringa dei prompt o sanitizzazione dei percorsi file, con container che esegue come utente root.

## 5. Le 10 Domande a cui il Codice NON Risponde
1. *Qual è la destinazione d'uso primaria degli asset?* (Videogiochi realtime Unity/Unreal, rendering VFX, prototipazione rapida, o stampa 3D?)
2. *L'esportazione Unity DEVE supportare il tipo Avatar Humanoid per tutte le mesh bipedi, o è accettabile un rig Generic sulle pose dinamiche?*
3. *Come deve comportarsi il sistema quando l'immagine in ingresso contiene un oggetto inanimato o uno sfondo complesso?*
4. *Qual è la policy di licenza target del committente per la distribuzione commerciale (open source permissivo, SaaS proprietario on-premise)?*
5. *È consentito l'uso di modelli cloud/API esterni per la rimozione sfondo o la classificazione, o tutto deve rimanere 100% locale offline?*
6. *Qual è l'hardware target minimo di produzione?* (16 GB VRAM consumer come RTX 4080/5070 Ti o server datacenter 24/48 GB VRAM?)
7. *Qual è la soglia di qualità vs velocità accettabile per gli utenti finali (es. generazione in 30 secondi a 512 voxel vs 3 minuti a 1024)?*
8. *Come deve essere risolta l'ambiguità fronte/retro su immagini di personaggi visti di spalle o di tre quarti?*
9. *È richiesto il supporto a scheletri facciali (occhi, bocca, mascella) e dita delle mani (finger rigging)?*
10. *Quale grado di interattività manuale deve avere l'utente sulla regolazione dei giunti prima dell'export finale?*

