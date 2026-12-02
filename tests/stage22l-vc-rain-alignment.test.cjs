const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");

const html = fs.readFileSync("index.html", "utf8");
const temperatureHelperStart = html.indexOf("function dailyTemperatureOutlierSources(");
const consensusStart = html.indexOf("function consensusRows(");
const consensusEnd = html.indexOf("\n\nconst v2ProviderIndexCache", consensusStart);
const loaderStart = html.indexOf("async function loadV2ProviderRows(");
const loaderEnd = html.indexOf("\n\nasync function loadVisualCrossingRainRows", loaderStart);
const vcStart = html.indexOf("async function loadVisualCrossingRainRows(");
const vcEnd = html.indexOf("\nlet verificationWeightsPromise", vcStart);
assert.ok(temperatureHelperStart >= 0 && consensusStart > temperatureHelperStart && consensusEnd > consensusStart, "temperature helper and consensusRows must exist");
assert.ok(loaderStart >= 0 && loaderEnd > loaderStart, "loadV2ProviderRows must exist");
assert.ok(vcStart >= 0 && vcEnd > vcStart, "loadVisualCrossingRainRows must exist");

const median = values => {
  const a = values.filter(v => v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v)))
    .map(Number).sort((x, y) => x - y);
  if (!a.length) return null;
  const m = Math.floor(a.length / 2);
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
};
const hasNumericValue = v => v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
const weightedRainValue = (pairs, weights, key, minSources = 3) => {
  if (!weights) return null;
  const usable = pairs.filter(x => x.row && hasNumericValue(x.row[key]) && Number(weights[x.name]) > 0);
  if (usable.length < minSources) return null;
  const total = usable.reduce((sum, x) => sum + Number(weights[x.name]), 0);
  return total > 0 ? usable.reduce((sum, x) => sum + Number(x.row[key]) * Number(weights[x.name]), 0) / total : null;
};
const circularMean = values => {
  const a = values.filter(hasNumericValue).map(Number);
  if (!a.length) return null;
  let x = 0, y = 0;
  a.forEach(v => { x += Math.cos(v * Math.PI / 180); y += Math.sin(v * Math.PI / 180); });
  return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
};
const spread = values => {
  const a = values.filter(hasNumericValue).map(Number);
  return a.length ? Math.max(...a) - Math.min(...a) : null;
};
const helpers = { median, hasNumericValue, weightedRainValue, circularMean, spread };

function testConsensusSeparatesRainAndWeatherHours() {
  const snippet = html.slice(temperatureHelperStart, consensusEnd);
  const modelRows = {
    "ECMWF IFS": [
      { time: "06:00", temp: 20, feel: 20, rain: 10, mm: 1, wind: 5, gust: 8, dir: 0, rh: 70, cloud: 50, uv: 1, code: 1, available: true },
      { time: "07:00", temp: 21, feel: 21, rain: 20, mm: 2, wind: 5, gust: 8, dir: 0, rh: 70, cloud: 50, uv: 1, code: 1, available: true },
      { time: "18:00", temp: 25, feel: 25, rain: 30, mm: 3, wind: 5, gust: 8, dir: 0, rh: 70, cloud: 50, uv: 1, code: 1, available: true }
    ],
    "Visual Crossing": [
      { time: "06:00", rainTime: null, temp: 22, feel: 22, rain: 99, mm: 9, wind: 6, gust: 9, dir: 0, rh: 71, cloud: 51, uv: 1, code: 1, available: true, rainAvailable: false },
      { time: "07:00", rainTime: "06:00", temp: 23, feel: 23, rain: 70, mm: 3, wind: 6, gust: 9, dir: 0, rh: 71, cloud: 51, uv: 1, code: 1, available: true, rainAvailable: true },
      { time: null, rainTime: "18:00", temp: 26, feel: 26, rain: 80, mm: 4, wind: 6, gust: 9, dir: 0, rh: 71, cloud: 51, uv: 1, code: 1, available: true, rainAvailable: true }
    ]
  };
  const script = snippet + "\nJSON.stringify(consensusRows(modelRows));";
  const rows = JSON.parse(vm.runInNewContext(script, { ...helpers, modelRows }));
  const at06 = rows.find(x => x.time === "06:00");
  const at07 = rows.find(x => x.time === "07:00");
  const at18 = rows.find(x => x.time === "18:00");
  assert.equal(at06.temp, 21, "weather at 06:00 uses VC raw 05:00");
  assert.equal(at06.rain, 40, "rain at 06:00 uses VC raw 06:00, not raw 05:00");
  assert.equal(at06.mm, 2);
  assert.equal(at06.rainSourceCount, 2);
  assert.equal(at07.temp, 22, "weather at 07:00 uses VC raw 06:00");
  assert.equal(at07.rain, 20, "rain at 07:00 does not reuse VC raw 06:00");
  assert.equal(at18.rain, 55, "rain at 18:00 includes VC raw 18:00");
  assert.equal(at18.sourceCount, 1, "VC raw 18:00 has no following-hour weather slot in range");
  assert.equal(at18.rainSourceCount, 2);
}

async function testProviderLoadersKeepSeparateTimeKeys() {
  const hourly = [5, 6, 17, 18].map(hour => ({
    time: "2026-12-02T" + String(hour).padStart(2, "0") + ":00:00",
    temperature_2m: 20 + hour, apparent_temperature: 20 + hour,
    precipitation: hour / 10, precipitation_probability: hour * 5,
    wind_speed_10m: 5, wind_gusts_10m: 8, wind_direction_10m: 90,
    relative_humidity_2m: 70, cloud_cover: 50, uv_index: 1, conditions: "Clear"
  }));
  const fetchJsonBounded = async url => url.includes("index.json")
    ? { generated_at: new Date().toISOString(), courses: { Course: "course.json" } }
    : { courses: { Course: { "2026-12-02": { providers: { "Visual Crossing": { hourly } } } } } };
  const code = [
    "const v2ProviderIndexCache = {};",
    "const v2ProviderCourseCache = new Map();",
    html.slice(loaderStart, loaderEnd),
    html.slice(vcStart, vcEnd),
    "(async()=>{const a=await loadV2ProviderRows('Visual Crossing','Course','2026-12-02');",
    "const b=await loadVisualCrossingRainRows('Course','2026-12-02');",
    "return JSON.stringify({a:a.rows,b});})()"
  ].join("\n");
  const result = JSON.parse(await vm.runInNewContext(code, { fetchJsonBounded, hasNumericValue }));
  for (const rows of [result.a, result.b]) {
    const raw05 = rows.find(x => x.time === "06:00" && x.rainTime === null);
    const raw06 = rows.find(x => x.time === "07:00" && x.rainTime === "06:00");
    const raw17 = rows.find(x => x.time === "18:00" && x.rainTime === "17:00");
    const raw18 = rows.find(x => x.time === null && x.rainTime === "18:00");
    assert.ok(raw05, "raw VC 05:00 must feed weather 06:00 only");
    assert.ok(raw06, "raw VC 06:00 must feed rain 06:00 and weather 07:00");
    assert.ok(raw17, "raw VC 17:00 must feed rain 17:00 and weather 18:00");
    assert.ok(raw18, "raw VC 18:00 must feed rain 18:00 only");
  }
}


function testPersistentTemperatureOutlierIsExcludedForThatDay() {
  const snippet = html.slice(temperatureHelperStart, consensusEnd);
  const names = ["ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM", "Canada GEM", "ECMWF AIFS", "Visual Crossing", "Foreca"];
  const modelRows = Object.fromEntries(names.map(name => [name, Array.from({ length: 12 }, (_, i) => ({
    time: String(i + 6).padStart(2, "0") + ":00",
    temp: name === "Foreca" && i < 3 ? 27 : 20,
    feel: name === "Foreca" && i < 3 ? 35 : 21, rain: 0, mm: 0, wind: 5, gust: 8, dir: 90, rh: 70,
    cloud: 20, uv: 1, code: 0, available: true
  }))]));
  const script = snippet + "\nJSON.stringify(consensusRows(modelRows));";
  const rows = JSON.parse(vm.runInNewContext(script, { ...helpers, modelRows }));
  assert.ok(rows.every(row => row.temperatureExcludedSources.includes("Foreca")),
    "persistent isolated outlier is excluded from temperature fusion for the day");
  assert.ok(rows.every(row => row.temperatureSourceCount === 7));
  assert.ok(rows.every(row => row.temp === 20));
  assert.ok(rows.every(row => row.feel === 21), "feels-like fusion uses the same temperature-valid source set");
}
function testSingleHourTemperatureOutlierIsNotExcluded() {
  const snippet = html.slice(temperatureHelperStart, consensusEnd);
  const names = ["ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM", "Canada GEM", "ECMWF AIFS", "Visual Crossing", "Foreca"];
  const modelRows = Object.fromEntries(names.map(name => [name, Array.from({ length: 12 }, (_, i) => ({
    time: String(i + 6).padStart(2, "0") + ":00",
    temp: name === "Foreca" && i === 0 ? 27 : 20,
    feel: 21, rain: 0, mm: 0, wind: 5, gust: 8, dir: 90, rh: 70,
    cloud: 20, uv: 1, code: 0, available: true
  }))]));
  const script = snippet + "\nJSON.stringify(consensusRows(modelRows));";
  const rows = JSON.parse(vm.runInNewContext(script, { ...helpers, modelRows }));
  assert.ok(rows.every(row => !row.temperatureExcludedSources.includes("Foreca")),
    "one unusual hour must not exclude an entire source-day");
  assert.ok(rows.every(row => row.temperatureSourceCount === 8));
}



function testExternalProviderTemperatureParticipatesInFusion() {
  const snippet = html.slice(temperatureHelperStart, consensusEnd);
  const names = ["ECMWF AIFS", "ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM", "Canada GEM"];
  const modelRows = Object.fromEntries(names.map((name, i) => [name, Array.from({ length: 12 }, (_, h) => ({
    time: String(h + 6).padStart(2, "0") + ":00",
    temp: [21.3, 25.0, 25.4, 24.0, 23.3, 26.2][i],
    feel: [23.4, 27.0, 27.5, 27.8, 26.7, 27.5][i],
    rain: 0, mm: 0, wind: 5, gust: 8, dir: 90, rh: 70,
    cloud: 20, uv: 1, code: 0, available: true
  }))]));
  const externalRows = {
    "Foreca": Array.from({ length: 12 }, (_, h) => ({
      time: String(h + 6).padStart(2, "0") + ":00",
      temp: 28.6, feel: 29.0, rain: 0, mm: 0, wind: 5, gust: 8,
      dir: 90, rh: 70, cloud: 20, uv: 1, code: 0, available: true, rainAvailable: true
    }))
  };
  const script = snippet + "\\nJSON.stringify(consensusRows(modelRows, null, null, externalRows));";
  const rows = JSON.parse(vm.runInNewContext(script, { ...helpers, modelRows, externalRows }));
  assert.ok(rows.every(row => row.temperatureSourceCount === 7),
    "a valid external Foreca row must count as a temperature source");
  assert.ok(rows.every(row => row.temp === 25.4),
    "the fused temperature must include the external Foreca value in the seven-source median");
  assert.ok(rows.every(row => row.feel === 27.5),
    "feels-like fusion must include the same external source set");
}

function testRainAndWeatherFieldAvailabilityAreIndependent() {
  const snippet = html.slice(temperatureHelperStart, consensusEnd);
  const modelRows = {
    "ECMWF IFS": [{ time: "06:00", temp: 20, feel: 20, mm: null, rain: null, wind: 5, gust: 8, dir: 90, rh: 70, cloud: 20, uv: 1, code: 0, available: true, rainAvailable: false }],
    "NOAA GFS": [{ time: "06:00", temp: null, feel: null, mm: 1, rain: 60, wind: null, gust: null, dir: null, rh: null, cloud: null, uv: null, code: null, available: false, rainAvailable: true }],
    "JMA GSM": [{ time: "06:00", temp: 21, feel: 21, mm: 0.5, rain: 30, wind: 5, gust: 8, dir: 90, rh: 70, cloud: 20, uv: 1, code: 1, available: true, rainAvailable: true }]
  };
  const script = snippet + "\nJSON.stringify(consensusRows(modelRows));";
  const rows = JSON.parse(vm.runInNewContext(script, { ...helpers, modelRows }));
  const row = rows[0];
  assert.equal(row.temperatureSourceCount, 2, "temperature uses rows with valid weather fields");
  assert.equal(row.rainSourceCount, 2, "rain-only row still participates in rainfall fusion");
  assert.equal(row.rainProbabilitySourceCount, 2);
  assert.equal(row.rainAmountSourceCount, 2);
  assert.equal(row.temp, 20.5);
  assert.equal(row.rain, 45);
  assert.equal(row.mm, 0.75);
}

(async () => {
  testConsensusSeparatesRainAndWeatherHours();
  await testProviderLoadersKeepSeparateTimeKeys();
  testPersistentTemperatureOutlierIsExcludedForThatDay();
  testSingleHourTemperatureOutlierIsNotExcluded();
  testRainAndWeatherFieldAvailabilityAreIndependent();
  testExternalProviderTemperatureParticipatesInFusion();
  console.log("V33 rain alignment and conservative temperature fusion: PASS");
})().catch(error => { console.error(error); process.exitCode = 1; });
