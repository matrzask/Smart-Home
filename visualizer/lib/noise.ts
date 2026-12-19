// Szum czujników zmieniany na żywo: {"cmd": "noise", "params": {...}} na or/sim/control.
// Nazwy parametrów jak w config/sim.json, sekcja noise.
export const normalNoise = {
  temp_sd_c: 0.3,
  lux_rel_sd: 0.05,
  dropout_prob: 0.02,
  delay_ticks: 0,
  pir_detect_prob: 0.95,
  pir_false_prob: 0.01,
};
export const hardNoise: typeof normalNoise = {
  temp_sd_c: 0.6,
  lux_rel_sd: 0.1,
  dropout_prob: 0.1,
  delay_ticks: 3,
  pir_detect_prob: 0.8,
  pir_false_prob: 0.02,
};

/** Błąd parametrów szumu albo null. Symulator zna też inne parametry; tu tylko te z przycisków. */
export function noiseError(params: unknown): string | null {
  if (!params || typeof params !== "object" || Array.isArray(params))
    return "Brakuje parametrów szumu.";
  const entries = Object.entries(params);
  if (!entries.length) return "Brakuje parametrów szumu.";
  for (const [key, value] of entries) {
    if (!Object.hasOwn(normalNoise, key)) return `Nieznany parametr szumu: ${key}.`;
    if (typeof value !== "number" || !Number.isFinite(value) || value < 0)
      return `Parametr ${key} musi być liczbą nieujemną.`;
    if (key.endsWith("_prob") && value > 1) return `Parametr ${key} musi mieścić się w zakresie 0–1.`;
    if (key === "delay_ticks" && !Number.isInteger(value)) return "Opóźnienie musi być całkowitą liczbą kroków.";
  }
  return null;
}
