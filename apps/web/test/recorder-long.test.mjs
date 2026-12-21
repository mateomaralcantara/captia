import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const html = readFileSync(new URL("../../../tools/captia-local-v2/recorder-pro.html", import.meta.url), "utf8");
const block = html.slice(html.indexOf("const RECORD_MIB="), html.indexOf("$('start').onclick=async()=>"));
const mib = 1024 ** 2;
function setup(disk = true) {
  const elements = Object.fromEntries(["limit","bitrate","recordMode","disk","recordEstimate","stop","pause","recstate"].map(id=>[id,{addEventListener(){}}]));
  elements.limit.value = "120";
  elements.bitrate.value = "4";
  elements.recordMode.value = "video";
  elements.disk.checked = disk;
  let elapsed=0, stopped=0;
  const messages=[];
  const context=vm.createContext({
    $:id=>elements[id], window:{showSaveFilePicker(){}}, active:()=>!stopped,
    time:()=>elapsed, rec:{stop(){stopped++}}, activeMs:0, msg:m=>messages.push(m),
    clearInterval(){}
  });
  vm.runInContext(block,context);
  return {elements,messages,run:code=>vm.runInContext(code,context),setElapsed:v=>elapsed=v,stopped:()=>stopped};
}
test("grabación larga exige disco y calcula tamaño",()=>{
  const s=setup();
  assert.equal(s.run("currentRecordPlan().allowed"),true);
  assert.equal(s.run("currentRecordPlan().limitMs"),7200000);
  assert.equal(s.run("currentRecordPlan().diskLimit"),64*1024*mib);
  assert.equal(s.run("currentRecordPlan().estimatedGB").toFixed(2),"3.72");
  assert.equal(s.run("recordPlan(120,4,false,false).allowed"),false);
  assert.equal(s.run("recordPlan(30,4,false,false).allowed"),true);
  assert.equal(s.run("recordPlan(30,4,false,true).diskLimit"),1400*mib);
  for(const value of [60,120,180,360,480,720])assert.match(html,new RegExp('<option value="'+value+'">'));
  assert.match(setup(false).elements.recordEstimate.textContent,/activa el guardado/);
});
test("la duración se congela al iniciar y finaliza al alcanzarla",()=>{
  const s=setup();
  s.run("recordLimitMs=currentRecordPlan().limitMs");
  s.elements.limit.value="30";
  s.setElapsed(7199999);
  s.run("checkRecordingLimit()");
  assert.equal(s.stopped(),0);
  s.setElapsed(7200000);
  s.run("checkRecordingLimit()");
  assert.equal(s.stopped(),1);
  assert.equal(s.run("recordStopReason"),"Duración seleccionada alcanzada");
});
test("la importación conserva el límite del servidor",()=>{
  const s=setup();
  assert.equal(s.run("canImportRecording(false,1536*RECORD_MIB,1810)"),true);
  assert.equal(s.run("canImportRecording(false,1536*RECORD_MIB+1,1800)"),false);
  assert.equal(s.run("canImportRecording(false,1000,1811)"),false);
  assert.equal(s.run("canImportRecording(true,1000,60)"),false);
});
