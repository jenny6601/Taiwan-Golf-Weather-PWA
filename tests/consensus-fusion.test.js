const fs = require("node:fs");
const assert = require("node:assert/strict");

const html = fs.readFileSync("index.html", "utf8");
const helperStart = html.indexOf("function median(");
const consensusStart = html.indexOf("function consensusRows(", helperStart);
const nextFunction = html.indexOf("\nasync function loadV2ProviderRows", consensusStart);
assert.ok(helperStart >= 0 && consensusStart > helperStart && nextFunction > consensusStart,
  "Could not locate the production consensus functions in index.html");

const helpers = html.slice(helperStart, consensusStart);
const consensusSource = html.slice(consensusStart, nextFunction);
const hasNumericValue = value =>
  value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
const fusion = new Function(
  "hasNumericValue",
  helpers + "\n" + consensusSource + "\nreturn {consensusRows,mergeV33ProviderWeights,V33_DEFAULT_TEMPERATURE_WEIGHTS,V33_DEFAULT_RAIN_WEIGHTS};"
)(hasNumericValue);
const {consensusRows,mergeV33ProviderWeights,V33_DEFAULT_TEMPERATURE_WEIGHTS,V33_DEFAULT_RAIN_WEIGHTS}=fusion;

const row = (values) => ({
  time: "10:00", available: true,
  temp: 22, feel: 22, rain: 0, mm: 0, code: 2,
  wind: 3, gust: 8, dir: 330, rh: 55, cloud: 50, uv: 4,
  ...values,
});

const core = {
  "ECMWF IFS": [row({temp:22.4,feel:22.9,rain:0,mm:0,wind:3.4,gust:19.8,dir:342,rh:56,code:2})],
  "NOAA GFS": [row({temp:23.9,feel:23.1,rain:0,mm:0,wind:5.1,gust:3.2,dir:321,rh:40,code:2})],
  "DWD ICON": [row({temp:23.0,feel:23.7,rain:0,mm:0,wind:2.6,gust:6.8,dir:344,rh:54,code:3})],
  "JMA GSM": [row({temp:22.9,feel:24.2,rain:null,mm:0,wind:4.3,gust:null,dir:204,rh:64,code:0})],
  "Canada GEM": [row({temp:24.5,feel:24.6,rain:0,mm:0,wind:2.9,gust:4.3,dir:300,rh:44,code:0})],
  "ECMWF AIFS": [row({temp:20.9,feel:21.6,rain:null,mm:0,wind:1.5,gust:null,dir:346,rh:60,code:2})],
};
const external = {
  "Visual Crossing": [row({temp:21.8,feel:21.8,rain:0,mm:0,wind:5.5,gust:9.4,dir:0,rh:56.36,code:2})],
  "Foreca": [row({temp:23.02,feel:23.02,rain:2,mm:0,wind:3.2,gust:13.27,dir:342,rh:51,code:3})],
};

const fused = consensusRows(core, null, null, external, {})[0];
assert.equal(fused.sourceCount, 8);
assert.equal(fused.modelCount, 8);
assert.ok(Math.abs(fused.temp - 22.836666666666662) < 1e-8, `actual fused temp=${fused.temp}`);
assert.equal(fused.rain, 0);
assert.equal(fused.mm, 0);
assert.ok(Math.abs(fused.wind - 3.3) < 1e-8);
assert.ok(Math.abs(fused.gust - 8.1) < 1e-8);
assert.equal(fused.rh, 55);
assert.ok(Math.abs(fused.dir - 329.6947757344966) < 1e-8);
assert.equal(fused.probabilityWeightingApplied, false);

// Missing-source renormalization: a single available source still uses its weight.
const oneSource = consensusRows(
  {"ECMWF IFS":[row({temp:18,rain:12,mm:0.4})]},
  {"ECMWF IFS":0.083333}, {"ECMWF IFS":0.083333}, {}, 
  {temperature_c:{"ECMWF IFS":0.10}}
)[0];
assert.equal(oneSource.temp,18);
assert.equal(oneSource.rain,12);
assert.equal(oneSource.mm,0.4);
assert.equal(oneSource.probabilityWeightingApplied,true);
assert.equal(oneSource.weightingApplied,true);

// Two available sources are normalized by their surviving original weights.
const twoSource = consensusRows({
  "ECMWF IFS":[row({temp:18,rain:10,mm:0.2})],
  "NOAA GFS":[row({temp:22,rain:30,mm:0.6})],
}, null, {"ECMWF IFS":0.08,"NOAA GFS":0.12}, {}, {
  temperature_c:{"ECMWF IFS":0.10,"NOAA GFS":0.30}
})[0];
assert.ok(Math.abs(twoSource.temp - 21) < 1e-8);
assert.ok(Math.abs(twoSource.rain - 22) < 1e-8);
assert.ok(Math.abs(twoSource.mm - 0.44) < 1e-8);
assert.equal(twoSource.probabilityWeightingApplied,true);

// Missing values are field-specific: a source with no rain still contributes temperature.
const fieldMissing = consensusRows({
  "ECMWF IFS":[row({temp:18,rain:null,mm:null})],
  "NOAA GFS":[row({temp:22,rain:40,mm:0.8})],
}, null, {"ECMWF IFS":0.08,"NOAA GFS":0.12}, {}, {
  temperature_c:{"ECMWF IFS":0.10,"NOAA GFS":0.30}
})[0];
assert.ok(Math.abs(fieldMissing.temp - 21) < 1e-8);
assert.equal(fieldMissing.rain,40);
assert.equal(fieldMissing.mm,0.8);
assert.equal(fieldMissing.probabilityWeightingApplied,true);


const tempWeights=mergeV33ProviderWeights(null,V33_DEFAULT_TEMPERATURE_WEIGHTS);
const rainWeights=mergeV33ProviderWeights(null,V33_DEFAULT_RAIN_WEIGHTS);
assert.ok(Math.abs(Object.values(tempWeights).reduce((a,b)=>a+b,0)-1)<1e-8);
assert.ok(Math.abs(Object.values(rainWeights).reduce((a,b)=>a+b,0)-1)<1e-4);
assert.equal(tempWeights["WWO"],0.06);
assert.equal(tempWeights["WeatherAPI"],0.06);
assert.equal(tempWeights["Xweather"],0.03);
assert.equal(rainWeights["WWO"],0.10);
assert.equal(rainWeights["WeatherAPI"],0.10);
assert.equal(rainWeights["Xweather"],0.08);
const allElevenExternal={
 ...external,
 "WWO":[row({temp:21.4,feel:21.4,rain:20,mm:0.2})],
 "WeatherAPI":[row({temp:22.2,feel:22.2,rain:25,mm:0.1})],
 "Xweather":[row({temp:20.8,feel:20.8,rain:0,mm:0})],
};
const fused11=consensusRows(core,null,null,allElevenExternal,{temperature_c:tempWeights})[0];
assert.equal(fused11.sourceCount,11);
assert.ok(Number.isFinite(fused11.temp));
assert.equal(fused11.tempSourceCount,11); // no source exceeds the MAD threshold in this fixture
console.log("V33 11-stream hourly consensus and initial-weight tests: PASS");

