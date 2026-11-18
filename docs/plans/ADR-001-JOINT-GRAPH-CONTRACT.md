# ADR-001: Contratto Grafo Giunti v2 (`joints_graph`) & Routing Rigging

- **Stato**: Approvato (Fase 1)
- **Data**: 2026-11-18
- **Autore**: Falco3DGen Architecture

## Contesto
In precedenza `rig_and_animate.py` passava a `blender_rig_pipeline.py` tramite `--joints_json` un dizionario piatto `{"joints": {name: [x, y, z]}}` solo per `resolved_rig_type == "humanoid"`. Il builder di Blender ignorava eventuali ossa aggiuntive o mancanti e cablava i 19 nomi fissi Unity Mecanim, rendendo impossibile:
- Rappresentare scheletri non-umanoidi (`quadruped`, `biped_nonhuman`, `bird`, `serpent_fish`, `generic_tree`) con numero variabile di ossa e gerarchia arbitraria.
- Distinguere tra modifiche manuali dell'utente (`manuale`, `auto+corretto`) e stima automatica (`auto`).
- Tracciare `rig_type`, `confidence`, `quality_gate_passed` e `fallback_reason` nel manifest esportato per Unity AssetPostprocessor e per la UI.

## Decisione: Contratto Schema `2.0` (`joints_graph`)

### Struttura JSON
```json
{
  "schema_version": "2.0",
  "rig_type": "humanoid | generic | prop",
  "template_type": "humanoid | quadruped | biped_nonhuman | bird | serpent_fish | generic_tree | prop",
  "joints_origin": "auto | manuale | auto+corretto",
  "confidence": 0.94,
  "quality_gate_passed": true,
  "fallback_reason": null,
  "facing_axis": "-Y",
  "coordinate_space": "blender_z_up",
  "bones": [
    {
      "id": "bone_hips",
      "name": "Hips",
      "parent": null,
      "head": [0.0, 0.0, 0.829],
      "tail": [0.0, 0.0, 1.025],
      "connect": false,
      "deform": true,
      "source_type": "template | added",
      "role": "root | spine | neck | head | clavicle | upper_arm | lower_arm | hand | upper_leg | lower_leg | foot | wing | tail | appendage",
      "side": "center | left | right",
      "roll_deg": 0.0
    }
  ]
}
```

### Invarianti di Integrità del Grafo
Qualsiasi `SkeletonGraph` (umanoide o generico modificato) deve soddisfare tutte le seguenti proprietà prima di raggiungere Blender o l'export:
1. **Unica radice**: esiste esattamente un osso con `parent == null`.
2. **Nessun ciclo**: la relazione `parent -> child` forma una foresta connessa aciclica (DAG/albero).
3. **Nessun orfano**: ogni `parent != null` corrisponde al `name` di un osso esistente nello stesso grafo.
4. **Nomi unici e non vuoti**: nessuna duplicazione case-sensitive di `name` né stringhe vuote.
5. **Lunghezza non nulla**: ogni osso ha `||tail - head|| >= 1e-4` m nello spazio normalizzato.
6. **Regola Mecanim (Umanoidi)**: un grafo marcato `rig_type = "humanoid"` deve contenere tutte le 19 ossa canoniche (`Hips`, `Spine`, `Chest`, `Neck`, `Head`, `{Left|Right}Shoulder`, `{Left|Right}UpperArm`, `{Left|Right}LowerArm`, `{Left|Right}Hand`, `{Left|Right}UpperLeg`, `{Left|Right}LowerLeg`, `{Left|Right}Foot`). Se l'utente elimina o rinomina uno dei 19 nomi obbligatori, il grafo commuta automaticamente a `rig_type = "generic"` registrando il motivo in `fallback_reason`. Le ossa extra aggiunte (`source_type = "added"`) sono invece sempre consentite anche su `humanoid`.

### Retrocompatibilità `--joints_json`
`blender_rig_pipeline.py` e `SkeletonGraph.from_dict()` accettano:
- Oggetti v2 contenenti `"bones": [...]` (prioritari, con metadati completi e gerarchia variabile);
- Oggetti v1 legacy contenenti `"joints": {nome: [x, y, z]}` (convertiti automaticamente nelle 19 ossa Mecanim standard).

### Campi Obbligatori nel Manifest (`*_manifest.json`)
Ogni esecuzione di rigging scrive nel manifest:
- `rig_type`: scelta dell'utente / router (`auto | humanoid | generic | manual | prop`)
- `resolved_rig_type`: risultato finale applicato all'armatura (`humanoid | generic | prop`)
- `template_type`: template topologico di partenza
- `joints_origin`: `auto | manuale | auto+corretto`
- `confidence`: float `[0.0, 1.0]`
- `quality_gate_passed`: bool
- `fallback_reason`: string | null
- `facing_axis`: `"-Y"` o `"+Y"` (normalizzato a `"-Y"` in Blender / `"+Z"` in Unity FBX)
- `warnings`: lista di stringhe diagnostiche
