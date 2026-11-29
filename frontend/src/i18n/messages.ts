// Every visible text in one place, so an English version (as bimvibe needs)
// is one more object of the same type.

export const de = {
  appTitle: "IfcTriage",
  tagline: "Nur prüfen, was falsch ist. Korrigieren. IFC + BCF exportieren.",
  newModel: "Neues Modell",
  upload: {
    title: "IFC laden",
    drop: "IFC-Datei hierher ziehen oder klicken",
    profile: "Prüfprofil",
    start: "Prüfen",
    uploading: "Lade hoch …",
    localOnly: "Läuft lokal: Das Modell verlässt diesen Rechner nicht.",
  },
  check: {
    title: "Prüfe Modell …",
    failed: "Prüfung fehlgeschlagen",
    retry: "Zurück",
  },
  summary: {
    ok: "korrekt (ausgeblendet)",
    wrong: "falsch",
    unknown: "unsicher",
    done: "erledigt",
  },
  list: {
    filter: "Filter",
    filters: {
      open: "Offen",
      wrong: "Nur falsch",
      unknown: "Nur unsicher",
      done: "Erledigt",
      all: "Alle",
    },
    group: "Gruppieren",
    groups: {
      property: "Eigenschaft",
      ifcClass: "IFC-Klasse",
      storey: "Geschoss",
      none: "Keine",
    },
    empty: "Nichts mehr offen in diesem Filter.",
    noStorey: "ohne Geschoss",
  },
  viewer: {
    modes: { element: "Element", context: "Umgebung", all: "Gesamt" },
    contextLater: "Umgebung folgt (Nachbarn per Toleranz)",
    loading: "Lade 3D …",
  },
  panel: {
    nothingSelected: "Wähle links einen Befund.",
    current: "aktuell",
    suggestion: "Vorschlag",
    noSuggestion: "kein Vorschlag",
    accept: "Vorschlag übernehmen",
    own: "Eigener Wert",
    apply: "Übernehmen",
    decided: "Entschieden",
    undo: "Rückgängig",
    reason: "Begründung",
    otherProperties: "Weitere Eigenschaften dieses Elements",
    keys: "Enter übernehmen · J/K nächstes/voriges · U rückgängig · 1/3 Ansicht",
  },
  values: { true: "Ja", false: "Nein", null: "Unbekannt / leer" },
  export: {
    title: "Export",
    ifc: "Korrigiertes IFC",
    bcf: "BCF",
    csv: "Änderungsprotokoll (CSV)",
  },
  progress: (done: number, total: number) => `${done} / ${total} erledigt`,
};

export type Messages = typeof de;
export const t: Messages = de;
