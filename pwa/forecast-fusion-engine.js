/**
 * V33 all-source forecast fusion engine.
 * CWA is the verification truth, never a forecast input.
 * Missing source/variable values are excluded and remaining weights renormalized.
 */
const SOURCE_ORDER = [
  "ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM", "Canada GEM",
  "ECMWF AIFS", "Visual Crossing", "Foreca", "WWO", "Xweather",
  "WeatherAPI", "AccuWeather"
];

const DEFAULT_VARIABLES = {
  temperature_c: { field: "temp_c", metric: "MAE", floor: 0.25 },
  precip_mm: { field: "precip_mm", metric: "Weight_error_mm", floor: 0.05 },
  rain_probability_pct: { field: "precip_probability_pct", metric: "Brier_score", floor: 0.01 }
};

function finite(value) {
  return typeof value === "number" && Number.isFinite(value);
}

function clamp(value, low, high) {
  return Math.max(low, Math.min(high, value));
}

function sourceMetricWeight(source, variable, calibration, spec) {
  const record = calibration?.sources?.[source]?.[variable];
  if (!record || !Number.isFinite(record[spec.metric])) return 1;
  const minPairs = Number(calibration?.minimum_pairs ?? 100);
  if (Number(record.sample_count ?? 0) < minPairs) return 1;
  const error = Math.max(spec.floor, Number(record[spec.metric]));
  return 1 / error;
}

function fuseVariable(forecasts, variable, calibration, spec) {
  const candidates = [];
  for (const source of SOURCE_ORDER) {
    const row = forecasts?.[source];
    const value = row?.[spec.field];
    if (!row || !finite(value)) continue;
    const weight = sourceMetricWeight(source, variable, calibration, spec);
    candidates.push({ source, value, weight });
  }
  if (!candidates.length) return {
    value: null, source_count: 0, sources: [], weights: {}, confidence: "unavailable"
  };

  const total = candidates.reduce((sum, item) => sum + item.weight, 0);
  const weights = {};
  let value = 0;
  for (const item of candidates) {
    const normalized = item.weight / total;
    weights[item.source] = Number(normalized.toFixed(4));
    value += item.value * normalized;
  }

  const confidence = candidates.length >= 5 ? "high" :
    candidates.length >= 3 ? "moderate" :
    candidates.length >= 2 ? "limited" : "single_source";
  return {
    value: variable === "rain_probability_pct" ? Number(clamp(value, 0, 100).toFixed(1)) :
      Number(value.toFixed(2)),
    source_count: candidates.length,
    sources: candidates.map(item => item.source),
    weights,
    confidence
  };
}

/**
 * forecasts: { "ECMWF IFS": {temp_c, precip_mm, precip_probability_pct}, ... }
 * calibration: rolling CWA-derived per-source metrics; absent/immature metrics use equal prior.
 */
function fuseHourlyForecast(forecasts, calibration = null) {
  const variables = {};
  for (const [name, spec] of Object.entries(DEFAULT_VARIABLES)) {
    variables[name] = fuseVariable(forecasts, name, calibration, spec);
  }
  return {
    schema_version: 1,
    method: "available-source weighted mean; inverse verified error; per-variable renormalization",
    variables,
    source_coverage: SOURCE_ORDER.filter(source => forecasts?.[source]).length,
    available_sources: SOURCE_ORDER.filter(source => forecasts?.[source]),
    cwa_used_as_forecast_input: false
  };
}

export { fuseHourlyForecast, SOURCE_ORDER };
