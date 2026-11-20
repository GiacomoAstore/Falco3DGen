# Documentazione dello Stato Attuale di Falco3DGen (Falco3DGen)
**Data Snapshot**: 17 Novembre 2026  
**Branch**: `docs/state-snapshot` (derivato dal commit `47fa461`, tag `phase-2a-final`)  
**Modalità**: Sola lettura sul codice applicativo  

---

## Indice Generale dei Documenti

1. [01-SINTESI.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/01-SINTESI.md): Sintesi esecutiva in una pagina su prodotto, funzionalità end-to-end operative, lacune bloccanti, 10 rischi primari e 10 domande irrisolte.
2. [02-ARCHITETTURA.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/02-ARCHITETTURA.md): Mappa di container Docker, processi, porte, volumi, diagrammi Mermaid del flusso dati con formati intermedi, alberatura repository e comandi di bootstrap.
3. [03-TECNOLOGIE.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/03-TECNOLOGIE.md): Versioni esatte di sistema operativo, Python, PyTorch, CUDA, driver NVIDIA, Blender, runtime Blackwell sm_120 e inventario completo dei modelli AI con licenze e footprint VRAM.
4. [04-PIPELINE.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/04-PIPELINE.md): Analisi stage-by-stage della generazione 3D (preprocessing, MoGe-2, sparse DiT, shape slat, texture slat, estrazione mesh e dispatch rigging) con file, funzioni, tempi e failure point.
5. [05-FUNZIONI.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/05-FUNZIONI.md): Matrice esaustiva di tutte le funzionalità dell'applicazione (Web UI ed endpoint API REST), trigger, posizioni file:riga, stato di maturità e prove di verifica.
6. [06-UI-GRAFICA.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/06-UI-GRAFICA.md): Disamina dettagliata dell'interfaccia web glassmorphic (`index.html`), flussi utente, integrazione `<model-viewer>`, toast/progress bar, 4 screenshot documentati e difetti grafici non rifiniti.
7. [07-EXPORT-BLENDER-UNITY.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/07-EXPORT-BLENDER-UNITY.md): Specifiche dei formati esportati (.glb, .blend, .fbx), convenzioni assi/scale, compatibilità verificata vs ipotizzata in Blender e Unity Mecanim.
8. [08-RIGGING-STATO.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/08-RIGGING-STATO.md): Confronto tra rigger legacy e rigger v2, cronologia degli Architecture Decision Records (ADR-01 a ADR-09), metriche su fixture, stato congelato al tag `phase-2a-final` e problemi aperti.
9. [09-TEST-E-QUALITA.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/09-TEST-E-QUALITA.md): Censimento delle suite di test in `tests/`, fixture sintetiche e reali, comandi di riproduzione, esiti, tempi misurati e aree prive di copertura.
10. [10-LICENZE-E-DIPENDENZE.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/10-LICENZE-E-DIPENDENZE.md): Quadro legale e di conformità su modelli neurali, dataset e librerie, con focus su vincoli commerciali (DINOv3, RMBG-2.0, Blender GPL) e obblighi di attribuzione.
11. [11-LIMITI-NOTI-E-DEBITO.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/11-LIMITI-NOTI-E-DEBITO.md): Catalogo sistematico dei bug riproducibili, valori hardcoded, censimento grep di TODO/FIXME/HACK, fragilità infrastrutturali e rischi di sicurezza.
12. [12-REGOLE-E-PROCESSO.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/12-REGOLE-E-PROCESSO.md): Regole di ingaggio attive (`GEMINI.md`, `AGENTS.md`), convenzioni git, iter autorizzativo del committente e cronologia delle revisioni strategiche.
13. [13-DOMANDE-APERTE.md](file:///c:/Users/Utente/Downloads/Falco3DGen/docs/state/13-DOMANDE-APERTE.md): Elenco categorizzato delle decisioni di prodotto e architetturali pendenti che richiedono input vincolante dal committente prima di qualsiasi ripresa di codice.
14. [CHANGELOG.md](file:///c:/Users/Utente/Downloads/Falco3DGen/CHANGELOG.md): Registro cronologico retroattivo delle versioni e delle modifiche, ricostruito dai commit git e dai tag del repository secondo lo standard Keep a Changelog.

