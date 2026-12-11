const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const OWNER = "jenny6601", REPO = "Taiwan-Golf-Weather-PWA";
const REQUESTED_DATE = process.env.STAGE22O_DATE || "";
const RAW = "https://raw.githubusercontent.com/" + OWNER + "/" + REPO;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function getJson(url, attempts = 4) {
  let last;
  for (let i=0;i<attempts;i++) {
    try { const r=await fetch(url,{headers:{"cache-control":"no-cache"}}); if(!r.ok)throw Error("HTTP "+r.status+" "+url); return await r.json(); }
    catch(e){last=e;await sleep(400*(i+1));}
  }
  throw last;
}
async function mapLimit(items,limit,fn){
  const out=new Array(items.length);let next=0;
  await Promise.all(Array.from({length:limit},async()=>{while(true){const i=next++;if(i>=items.length)return;out[i]=await fn(items[i],i);}}));
  return out;
}
const numeric=v=>v!==null&&v!==undefined&&v!==""&&Number.isFinite(Number(v));
function mapVcRain(rows,mode){
  return rows.filter(x=>{const h=Number(String(x.time||"").slice(11,13));return h>=5&&h<=(mode==="baseline"?17:18);}).map(x=>{
    const h=Number(String(x.time).slice(11,13));
    const base={mm:x.precipitation??null,rain:x.precipitation_probability??null,temp:x.temperature_2m??null,feel:x.apparent_temperature??null,wind:x.wind_speed_10m??null,gust:x.wind_gusts_10m??null,dir:x.wind_direction_10m??null,rh:x.relative_humidity_2m??null,cloud:x.cloud_cover??null,uv:x.uv_index??null,code:null,available:numeric(x.temperature_2m)&&numeric(x.precipitation)&&numeric(x.wind_speed_10m)};
    if(mode==="baseline")return {...base,time:String(h+1).padStart(2,"0")+":00"};
    return {...base,time:h<=17?String(h+1).padStart(2,"0")+":00":null,rainTime:h>=6&&h<=18?String(h).padStart(2,"0")+":00":null,rainAvailable:numeric(x.precipitation)||numeric(x.precipitation_probability)};
  }).filter(x=>mode==="baseline"?/^\d{2}:\d{2}$/.test(x.time):/^\d{2}:\d{2}$/.test(x.time||"")||/^\d{2}:\d{2}$/.test(x.rainTime||""));
}
async function main(){
  const html=fs.readFileSync("index.html","utf8");
  const start=html.indexOf("function median("),end=html.indexOf("\nconst v2ProviderIndexCache",start);
  assert.ok(start>=0&&end>start,"cannot extract exact candidate fusion function");
  const fusion=html.slice(start,end)+"\nJSON.stringify(consensusRows(modelRows,null,null,externalRows));";
  const runFusion=(modelRows,externalRows)=>JSON.parse(vm.runInNewContext(fusion,{modelRows,externalRows,hasNumericValue:numeric}));
  const [ci,vi]=await Promise.all([getJson(RAW+"/course-cache/index.json"),getJson(RAW+"/visual-crossing-cache/index.json")]);
  const DATE=REQUESTED_DATE||String(ci.generated_at||"").slice(0,10);
  assert.match(DATE,/^\d{4}-\d{2}-\d{2}$/,"replay date must be YYYY-MM-DD");
  const courses=Object.entries(ci.courses||{});
  assert.equal(courses.length,57,"course-cache must contain 57 courses");
  assert.equal(Object.keys(vi.courses||{}).length,57,"VC cache must contain 57 courses");
  const per=await mapLimit(courses,4,async([name,path])=>{
    const vp=vi.courses[name];assert.ok(vp,"missing VC path "+name);
    const [core,vc]=await Promise.all([getJson(RAW+"/course-cache/"+path),getJson(RAW+"/visual-crossing-cache/"+vp)]);
    const models=core.courses?.[name]?.dates?.[DATE]?.modelRows;
    const hours=vc.courses?.[name]?.[DATE]?.providers?.["Visual Crossing"]?.hourly;
    assert.ok(models&&Object.keys(models).length,"missing model rows "+name);
    assert.ok(Array.isArray(hours),"missing VC hours "+name);
    const before=runFusion(models,{"Visual Crossing":mapVcRain(hours,"baseline")});
    const after=runFusion(models,{"Visual Crossing":mapVcRain(hours,"candidate")});
    const map=rows=>Object.fromEntries(rows.map(x=>[x.time,x])),b=map(before),a=map(after);
    const slots=Array.from({length:13},(_,i)=>String(i+6).padStart(2,"0")+":00");
    assert.ok(slots.every(h=>b[h]&&a[h]),"missing fused hours "+name);
    let wd=0,rd=0,sc=0; const rainDiffs=[];
    for(const h of slots){
      for(const k of ["temp","feel","wind","gust","dir","rh","cloud","uv","code","sourceCount"])if(JSON.stringify(b[h][k]??null)!==JSON.stringify(a[h][k]??null))wd++;
      for(const k of ["rain","mm"])if(JSON.stringify(b[h][k]??null)!==JSON.stringify(a[h][k]??null))rd++;
      if(JSON.stringify([b[h].rain,b[h].mm])!==JSON.stringify([a[h].rain,a[h].mm]))rainDiffs.push({hour:h,baseline:{probability:b[h].rain,amountMm:b[h].mm},candidate:{probability:a[h].rain,amountMm:a[h].mm},rainSources:{baseline:b[h].rainSourceCount,candidate:a[h].rainSourceCount}});
      if(b[h].rainSourceCount!==a[h].rainSourceCount)sc++;
    }
    return {course:name,modelCount:Object.keys(models).length,baselineVcRows:mapVcRain(hours,"baseline").length,candidateVcRows:mapVcRain(hours,"candidate").length,weatherChanged:wd,rainChanged:rd,rainSourceCountChanged:sc,rainDiffs};
  });
  const summary={date:DATE,coreIndexGeneratedAt:ci.generated_at,vcIndexGeneratedAt:vi.generated_at,courseCount:per.length,totalWeatherFieldDifferences:per.reduce((n,x)=>n+x.weatherChanged,0),coursesWithWeatherDifferences:per.filter(x=>x.weatherChanged).length,totalRainFieldDifferences:per.reduce((n,x)=>n+x.rainChanged,0),coursesWithRainDifferences:per.filter(x=>x.rainChanged).length,coursesWithRainSourceCountDifferences:per.filter(x=>x.rainSourceCountChanged).length,baselineVcRows:per.reduce((n,x)=>n+x.baselineVcRows,0),candidateVcRows:per.reduce((n,x)=>n+x.candidateVcRows,0),perCourse:per};
  fs.mkdirSync("stage22o-artifacts",{recursive:true});
  fs.writeFileSync("stage22o-artifacts/stage22o-summary.json",JSON.stringify(summary,null,2));
  fs.writeFileSync("stage22o-artifacts/stage22o-summary.md",[
    "# Stage 22O — 57-course real-cache fusion replay","",
    "- Date: "+DATE,"- Core cache: "+ci.generated_at,"- VC cache: "+vi.generated_at,"- Courses replayed: "+per.length+"/57",
    "- Baseline / candidate VC rows: "+summary.baselineVcRows+" / "+summary.candidateVcRows,
    "- Courses with changed weather fusion: "+summary.coursesWithWeatherDifferences,
    "- Courses with changed rain fusion: "+summary.coursesWithRainDifferences,
    "- Courses with changed rain-source counts: "+summary.coursesWithRainSourceCountDifferences,"",
    "| Course | Baseline VC rows | Candidate VC rows | Weather diffs | Rain diffs | Rain source count diffs |","|---|---:|---:|---:|---:|---:|",
    ...per.map(x=>"| "+x.course+" | "+x.baselineVcRows+" | "+x.candidateVcRows+" | "+x.weatherChanged+" | "+x.rainChanged+" | "+x.rainSourceCountChanged+" |")
  ].join("\n"));
  assert.equal(summary.coursesWithWeatherDifferences,0,"non-rain weather fusion changed");
  assert.equal(summary.coursesWithRainSourceCountDifferences,0,"rain source counts unexpectedly changed");
  console.log(JSON.stringify(summary,null,2));
}
main().catch(e=>{console.error(e);process.exit(1);});
