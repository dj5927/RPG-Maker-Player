'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const vm=require('node:vm'),cp=require('node:child_process'),timers=require('node:timers');
const {createControl,resolveParent,createPauseBoundary}=require('./pmjs-parent-session.cjs');
const wait=ms=>new Promise(r=>timers.setTimeout(r,ms));
async function main(){
 const scheduler=process.argv[2];
 const uid=process.getuid();
 const d=fs.mkdtempSync(path.join(os.tmpdir(),'pmjs-parent-test-'));
 try {
  const marker=path.join(d,'pause'),fifo=path.join(d,'fifo');
  assert.equal(cp.spawnSync('/usr/bin/mkfifo',['-m','600',fifo]).status,0);
  assert.equal(resolveParent({}),null);
  const identity={BANANA_DUO_MVMZ_SESSION:'duolite-mvmz-owner-v1',BANANA_MVMZ_PARENT_PID:'123',BANANA_SA_PAUSE_FILE:'/run/banana/rpg-pause-123',BANANA_RA_CMD:'/run/banana/retroarch.cmd',BANANA_DRM_LEASE_FD:'4',BANANA_TOP:'DSI-1',BANANA_BOTTOM:'DP-1',BANANA_TOP_ROTATION:'270'};
  assert.equal(resolveParent(identity,123,0).marker,identity.BANANA_SA_PAUSE_FILE);
  assert.equal(resolveParent({...identity,BANANA_DUO_MVMZ_SESSION:'duolite-mvmz-owner-test-v1'},123,0).marker,identity.BANANA_SA_PAUSE_FILE);
  assert.throws(()=>resolveParent(identity,124,0),/mismatch/);
  assert.throws(()=>resolveParent(identity,123,102),/mismatch/);
  const c=createControl(marker,fifo,uid);
  let calls=[];
  const context=vm.createContext({PMJS:{},performance, console, NativeHost:{runtime:{scheduling:timers}}});
  vm.runInContext(fs.readFileSync(scheduler,'utf8'),context);
  const tasks=context.PMJS.tasks;
  const audio={state:'running',suspend(){this.state='suspended';calls.push('suspend');},resume(){this.state='running';calls.push('resume');}};
  const gate=createPauseBoundary(c,tasks,audio);
  vm.runInContext('globalThis.fired=0; setTimeout(()=>fired++,80);',context);
  assert.equal(gate.poll(),false);gate.presented();
  assert.equal(fs.readFileSync(marker+'.ack','utf8'),'running\n');
  fs.writeFileSync(marker,'',{mode:0o600});
  assert.equal(gate.poll(),true); gate.captured();
  assert.equal(audio.state,'suspended'); assert.equal(fs.readFileSync(marker+'.ack','utf8'),'paused\n');
  tasks.nextTick(()=>calls.push('nextTick'),[]);
  tasks.enqueue(()=>calls.push('event'));
  await wait(150);
  assert.equal(context.fired,0);assert.deepEqual(calls,['suspend']);
  fs.unlinkSync(marker);assert.equal(gate.poll(),false);
  // A running acknowledgement must wait until a new frame is presented.
  assert.equal(fs.readFileSync(marker+'.ack','utf8'),'paused\n');
  gate.presented();assert.equal(fs.readFileSync(marker+'.ack','utf8'),'running\n');
  await wait(120);assert.equal(context.fired,1);
  assert.deepEqual([...calls].sort(),['suspend','resume','event','nextTick'].sort());
  audio.state='suspended'; fs.writeFileSync(marker,'',{mode:0o600});
  assert.equal(gate.poll(),true);gate.captured();fs.unlinkSync(marker);
  assert.equal(gate.poll(),false);gate.presented();assert.equal(audio.state,'suspended');
  const w=fs.openSync(fifo,fs.constants.O_WRONLY|fs.constants.O_NONBLOCK);
  fs.writeSync(w,'QU');assert.deepEqual(gate.commands(),[]);
  fs.writeSync(w,'IT\nRESET\nOTHER\n');assert.deepEqual(gate.commands(),['QUIT','RESET']);
  fs.closeSync(w);
  fs.symlinkSync(fifo,marker);assert.throws(()=>gate.poll(),/invalid parent/);fs.unlinkSync(marker);
  gate.close();tasks.stop();
  console.log('PASS parent session, pause/resume, input command FIFO, scheduler deadline and audio-state ownership');
 } finally {fs.rmSync(d,{recursive:true,force:true});}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
