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
const consensusRows = new Function(
  "hasNumericValue",
  helpers + "\n" + consensusSource + "\nreturn consensusRows;"
)(hasNumericValue);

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
assert.ok(Math.abs(fused.temp - 22.95) < 1e-8);
assert.equal(fused.rain, 0);
assert.equal(fused.mm, 0);
assert.ok(Math.abs(fused.wind - 3.3) < 1e-8);
assert.ok(Math.abs(fused.gust - 8.1) < 1e-8);
assert.equal(fused.rh, 55);
assert.ok(Math.abs(fused.dir - 329.6947757344966) < 1e-8);
assert.equal(fused.probabilityWeightingApplied, false);

// A single historically weighted source must not override a three-source
// current median; the production minimum is three currently available sources.
const weightedInput = {
  "ECMWF IFS": [row({rain:10})],
  "NOAA GFS": [row({rain:30})],
  "DWD ICON": [row({rain:50})],
};
const fallback = consensusRows(
  weightedInput, null, {"ECMWF IFS":1}, {}, {}
)[0];
assert.equal(fallback.rain, 30);
assert.equal(fallback.probabilityWeightingApplied, false);

// The equal-source median must adapt to the sources actually present at each lead.
const threeSources = consensusRows({
  "ECMWF IFS": [row({temp:20})],
  "NOAA GFS": [row({temp:22})],
  "JMA GSM": [row({temp:28})],
}, null, null, {}, {})[0];
assert.equal(threeSources.modelCount, 3);
assert.equal(threeSources.temp, 22);

const twoSources = consensusRows({
  "ECMWF IFS": [row({temp:20})],
  "NOAA GFS": [row({temp:28})],
}, null, null, {}, {})[0];
assert.equal(twoSources.modelCount, 2);
assert.equal(twoSources.temp, 24);

const oneSource = consensusRows({
  "NOAA GFS": [row({temp:28})],
}, null, null, {}, {})[0];
assert.equal(oneSource.modelCount, 1);
assert.equal(oneSource.temp, 28);

console.log("Dynamic-source median tests: PASS");
console.log("Eight-source hourly consensus tests: PASS");
