# 13. Domande Aperte e Decisioni di Prodotto Pendenti
**Data Snapshot**: 17 Novembre 2026 | **Commit Base**: `47fa461` (tag `phase-2a-final`) | **Branch**: `docs/state-snapshot`

---

## 1. Decisioni di Business, Target Utente e Monetizzazione

1. **Destinazione d'Uso Primaria dell'Applicazione**:
   - *Domanda*: Chi è l'utente target principale del prodotto finale?
     - Studi di sviluppo videogiochi indie/professionali (richiedono compatibilità Unity/Unreal rigorosa, topologia pulita quad-dominant e asset pronti all'animazione).
     - Creatori di contenuti, grafici e agenzie pubblicitarie (richiedono estetica PBR elevata e rendering rapido).
     - Piattaforme di e-commerce / scansione 3D (richiedono precisione metrica dimensionale e formati statici leggeri).
     - Hobbyisti / Maker (priorità a facilità d'uso e modelli 3D stampabili).

2. **Modello di Distribuzione e Vincoli di Licenza**:
   - *Domanda*: Come verrà distribuito il software (servizio cloud SaaS ad abbonamento, applicazione desktop locale on-premise, o repository open-source)?
   - *Impatto*: I modelli neurali attuali DINOv3 e RMBG-2.0 hanno licenze restrittive **non-commerciali** (Meta Research e CC-BY-NC 4.0). Se il prodotto finale deve generare ricavi commerciali diretti, è tassativo sostituire tali modelli con alternative permissive (es. DINOv2 / BiRefNet) prima di qualsiasi rilascio pubblico.

---

## 2. Decisioni Tecniche e Requisiti di Rigging

3. **Requisiti Unity Mecanim: Humanoid vs Generic**:
   - *Domanda*: L'Avatar Humanoid di Unity deve essere garantito per *qualsiasi* mesh bipede, oppure è accettabile esportare le mesh in pose dinamiche come rig di tipo **Generic**?
   - *Contesto*: Se l'Avatar Humanoid è obbligatorio per tutte le mesh bipedi, il software deve implementare obbligatoriamente un modulo di normalizzazione della posa che deformi la mesh generata (A-pose o braccio piegato) in una T-pose geometricamente retta prima del bind pose.

4. **Livello di Dettaglio dello Scheletro (Dita e Volto)**:
   - *Domanda*: È richiesto il rigging delle dita delle mani (finger rigging a 15 ossa per mano) e blendshapes facciali per espressioni/lip-sync, oppure lo scheletro Mecanim a 19/21 ossa principali (braccia, gambe, colonna, testa rigida) è considerato sufficiente?

5. **Motore Neurale per Animali e Creature (UniRig)**:
   - *Domanda*: È confermata l'adozione di UniRig (ADR-02) per il ramo animali/creature, considerando che i pesi del modello richiedono GPU con almeno 16-24 GB di VRAM dedicata e dipendenze C++ proprietarie, o si preferisce un approccio euristico/statico per gli animali nella fase iniziale?

---

## 3. Vincoli Hardware, Prestazioni e Pipeline

6. **Budget Hardware di Riferimento (VRAM Minima Target)**:
   - *Domanda*: Qual è la scheda grafica minima su cui il sistema deve poter operare in produzione?
     - 16 GB VRAM (RTX 4080 / RTX 5070 Ti consumer): richiede l'uso permanente della modalità `--low_vram` con scaricamento continuo su CPU.
     - 24 GB VRAM (RTX 3090 / 4090 o A5000): permette l'inferenza full-GPU contemporanea in meno di 25 secondi.
     - Cloud Multi-GPU (A100 / H100): rimuove qualsiasi collo di bottiglia di memoria ma introduce costi di hosting orario.

7. **Trade-Off Velocità vs Precisione Geometrica**:
   - *Domanda*: È preferibile una pipeline rapida (risoluzione 512 voxel, 8 sampling steps, tempo totale ~25 secondi) o una pipeline ad alta fedeltà (risoluzione 1024 voxel, 20 steps, texture 2K, tempo totale ~90-120 secondi)?

8. **Convenzione Assi e Allineamento Frontale**:
   - *Domanda*: Come deve essere risolta l'incoerenza geometrica rilevata su MoGe-2 / Falco3DGen (mesh che guardano verso $+Y$ a fronte di un sistema di rig e convenzioni Blender che assumono $-Y$)?
   - *Proposta da validare*: Formalizzare un ADR che imponga la convenzione reale prodotta dalla rete Neurale ($+Y$ come fronte del personaggio in Blender) e aggiornare coerentemente la matrice di orientamento in `joint_estimator.py` e nell'export FBX.

---

## 4. Gestione Dati e Privacy Utente

9. **Policy di Conservazione File e Spazio Disco**:
   - *Domanda*: Per quanto tempo devono essere conservati i file temporanei nella cartella `/app/tmp` e `/app/exports`? È richiesta una politica di eliminazione automatica dopo un'ora o un comando manuale di pulizia nella UI?

10. **Esecuzione Offline vs Dipendenze di Rete**:
    - *Domanda*: L'ambiente deve poter funzionare in totale isolamento di rete (air-gapped offline), oppure è ammessa la connessione verso CDN esterne per font/icone e l'hub HuggingFace per l'aggiornamento dei pesi?

