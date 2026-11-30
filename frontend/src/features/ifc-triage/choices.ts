// The person's choice of properties, remembered for the next model. Plain logic.

import { t } from "@/i18n/messages";
import {
  type PropertiesResponse,
  type PropertyChoice,
  choiceKey,
} from "@/lib/api";

const STORAGE_KEY = "ifctriage.properties";

const STANDARD = ["IsExternal", "LoadBearing", "PredefinedType"];

export const DEFAULT_CHOICES: PropertyChoice[] = STANDARD.map((name) => ({
  source: "standard",
  name,
}));

/** For people; standard properties get their German name from the model's offer. */
export function choiceLabel(
  choice: PropertyChoice,
  offered?: PropertiesResponse,
): string {
  if (choice.source === "pset") return `${choice.name} (${choice.pset})`;
  if (choice.source === "classification")
    return `${t.setup.classificationTitle} ${choice.name}`;
  return offered?.standard.find((p) => p.name === choice.name)?.label ?? choice.name;
}

/** Whether the model offers the choice (and it can be checked). */
export function isOffered(
  choice: PropertyChoice,
  offered: PropertiesResponse,
): boolean {
  switch (choice.source) {
    case "standard":
      return offered.standard.some((p) => p.name === choice.name);
    case "classification":
      return offered.classifications.some(
        (p) => p.name === choice.name && p.supported,
      );
    case "pset":
      // Typed in by the person (not in the model yet): always keep it.
      if (choice.kind) return true;
      return offered.psets.some(
        (s) =>
          s.name === choice.pset &&
          s.properties.some((p) => p.name === choice.name && p.supported),
      );
  }
}

/** The last choice, or the standard properties. */
export function loadChoices(): PropertyChoice[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
    if (Array.isArray(raw) && raw.length > 0) {
      return raw.filter(
        (c): c is PropertyChoice =>
          typeof c === "object" &&
          c !== null &&
          ["standard", "pset", "classification"].includes(c.source) &&
          typeof c.name === "string",
      );
    }
  } catch {
    // unreadable storage: fall back to the defaults
  }
  return DEFAULT_CHOICES;
}

export function saveChoices(choices: PropertyChoice[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(choices));
}

/** Add `choice` unless an equal one is selected. */
export function withChoice(
  choices: PropertyChoice[],
  choice: PropertyChoice,
): PropertyChoice[] {
  const key = choiceKey(choice);
  return choices.some((c) => choiceKey(c) === key)
    ? choices
    : [...choices, choice];
}
