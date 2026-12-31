import { strict as assert } from "node:assert";
import { fuseHourlyForecast } from "../pwa/forecast-fusion-engine.js";

const result = fuseHourlyForecast({
  "ECMWF IFS": { temp_c: 20, precip_mm: 1, precip_probability_pct: 40 },
  "NOAA GFS": { temp_c: 22, precip_mm: null, precip_probability_pct: 60 },
  "WWO": { temp_c: null, precip_mm: 3, precip_probability_pct: 80 },
  "Xweather": { temp_c: 24, precip_mm: 2, precip_probability_pct: null }
});
assert.equal(result.variables.temperature_c.source_count, 3);
assert.equal(result.variables.precip_mm.source_count, 3);
assert.equal(result.variables.rain_probability_pct.source_count, 3);
assert.equal(result.cwa_used_as_forecast_input, false);
assert.ok(result.variables.precip_mm.value > 0);
console.log("all-source fusion missing-value and per-variable normalization tests passed");
