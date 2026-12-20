/* 12-source forecast fusion engine — preview module
 * Missing values are excluded per variable; no zero-fill.
 * Inputs: [{id,name,issuedAt,weight,temperatureC,rainMm,rainProbability}]
 */
(function (root) {
  "use strict";
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const num = x => x === null || x === undefined || x === "" || !Number.isFinite(Number(x)) ? null : Number(x);
  function median(a) {
    if (!a.length) return null;
    const s = [...a].sort((x,y)=>x-y), m=Math.floor(s.length/2);
    return s.length%2 ? s[m] : (s[m-1]+s[m])/2;
  }
  function fuseField(rows, field, opts={}) {
    const valid = rows.map(r => ({...r, value:num(r[field])}))
      .filter(r => r.value !== null && (!opts.min || r.value >= opts.min) && (!opts.max || r.value <= opts.max));
    if (!valid.length) return {value:null,count:0,coverage:0,confidence:"無資料",used:[]};
    const mid = median(valid.map(r=>r.value));
    const deviations = valid.map(r=>Math.abs(r.value-mid));
    const mad = median(deviations) || 0;
    const kept = valid.filter(r => valid.length < 4 || mad === 0 || Math.abs(r.value-mid) <= Math.max(opts.outlierFloor || 0.8, 3*1.4826*mad));
    const weighted = kept.map(r => {
      const freshness = r.ageHours == null ? 1 : clamp(Math.exp(-Math.max(0,r.ageHours)/(opts.halfLifeHours||18)),.15,1);
      const quality = clamp(num(r.qualityScore) ?? 1, .2, 1);
      const w = clamp(num(r.weight) ?? 1, .05, 3) * freshness * quality;
      return {id:r.id,name:r.name||r.id,value:r.value,w};
    }).filter(x=>x.w>0);
    const sum=weighted.reduce((s,x)=>s+x.w,0);
    const value=sum ? weighted.reduce((s,x)=>s+x.value*x.w,0)/sum : median(kept.map(r=>r.value));
    const spread=kept.length>1 ? Math.sqrt(kept.reduce((s,r)=>s+(r.value-value)**2,0)/kept.length) : 0;
    const coverage=Math.round(100*kept.length/12);
    const confidence=kept.length>=8 && spread<1.5 ? "高" : kept.length>=5 && spread<2.8 ? "中" : kept.length>=3 ? "有限" : "低";
    return {value:Number(value.toFixed(1)),count:kept.length,coverage,spread:Number(spread.toFixed(2)),confidence,used:weighted.map(x=>x.name),excluded:valid.filter(x=>!kept.includes(x)).map(x=>x.name)};
  }
  function fuse(rows) {
    const temperature=fuseField(rows,"temperatureC",{min:-35,max:55,outlierFloor:1.2,halfLifeHours:24});
    const rainAmount=fuseField(rows,"rainMm",{min:0,max:300,outlierFloor:2,halfLifeHours:18});
    const rainProbability=fuseField(rows,"rainProbability",{min:0,max:100,outlierFloor:20,halfLifeHours:18});
    return {temperature,rainAmount,rainProbability,sourceCount:rows.length,generatedAt:new Date().toISOString(),
      note:"各氣象要素獨立融合；缺值不補零；資料新鮮度與品質分數會調整權重。"};
  }
  root.TwelveSourceFusion={fuse,fuseField};
})(typeof window!=="undefined"?window:globalThis);
