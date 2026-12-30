// Synthetic test tone only; uses SDL dummy audio and headless Mesa.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),timers=require('node:timers');
const {createPauseBoundary}=require('./pmjs-parent-session.cjs');
const wait=ms=>new Promise(r=>timers.setTimeout(r,ms));
async function main(){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'rpgmp-native-audio-'));
 const native=require(process.argv[2]);
 let initialized=false;
 try{
  // WAV test signal, non-musical: 440Hz at very low amplitude, 3 seconds.
  const frames=48000*3, b=Buffer.alloc(44+frames*2);
  b.write('RIFF',0);b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);
  b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(48000,24);b.writeUInt32LE(96000,28);
  b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(frames*2,40);
  for(let i=0;i<frames;i++)b.writeInt16LE(Math.round(80*Math.sin(i*2*Math.PI*440/48000)),44+i*2);
  fs.writeFileSync(path.join(root,'fixture.wav'),b);
  native.initialize({gameRoot:root,width:32,height:24,windowTitle:'Duo Lite audio QA'});initialized=true;
  const media=native.media, {handle}=media.loadAudio('fixture.wav',{intent:'music'});
  media.bindAudioContext(handle);
  assert.equal(media.playAudio(handle,true,0),true);
  const audio={state:'running',suspend(){media.setAudioContextSuspended(true);this.state='suspended';},resume(){media.setAudioContextSuspended(false);this.state='running';}};
  let marker=false,ack=[];
  const gate=createPauseBoundary({paused:()=>marker,ack:v=>ack.push(v),commands:()=>[],close(){}},{setParentPaused(){}},audio);
  await wait(200);
  let start=media.audioPosition(handle);
  marker=true;gate.poll();gate.captured();let frozen=media.audioPosition(handle);
  await wait(250);
  let still=media.audioPosition(handle);
  marker=false;gate.poll();gate.presented();await wait(250);
  let resumed=media.audioPosition(handle);
  assert.ok(start>0.025, 'playback must advance');
  assert.ok(Math.abs(still-frozen)<0.08,'paused audio position must remain stable');
  assert.ok(resumed-still>0.05,'resumed audio must advance');
  assert.deepEqual(ack,[true,false]);
  media.stopAudio(handle);media.releaseAudio(handle);
  console.log(JSON.stringify({start,frozen,still,resumed,result:'PASS actual native audio suspend/resume'}));
 }finally{if(initialized)native.runtime.quit();fs.rmSync(root,{recursive:true,force:true});}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
