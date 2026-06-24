import labels from "@/configs/field_labels.json";

type LabelConfig = {
  fields: Record<string, string>;
  values: Record<string, Record<string, string>>;
};

const config = labels as LabelConfig;

export function fieldLabel(field: string) {
  return config.fields[field] ?? field;
}

export function valueLabel(field: string, value: unknown) {
  if (value === null || value === undefined || value === "") {
    return "-";
  }
  if (typeof value === "boolean") {
    return config.values.boolean?.[String(value)] ?? String(value);
  }
  const text = String(value);
  return config.values[field]?.[text] ?? config.values.status?.[text] ?? text;
}

export function directionLabel(value: unknown) {
  if (value === null || value === undefined || value === "") {
    return "-";
  }
  const text = String(value);
  return config.values.direction?.[text] ?? text;
}

export function sourceLabel(value: unknown) {
  return valueLabel("source", value);
}

export function resultStatusLabel(value: unknown) {
  return valueLabel("result_status", value);
}

export function importanceLabel(value: unknown) {
  return valueLabel("importance", value);
}

export function verifiedStatusLabel(value: unknown) {
  return valueLabel("verified_status", value);
}

export function evidenceTypeLabel(value: unknown) {
  return valueLabel("evidence_type", value);
}
