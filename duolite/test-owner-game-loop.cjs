// Synthetic test of the actual patched PMJS frame loop and input filter.
'use strict';
const assert=require('node:assert/strict'),path=require('node:path'),timers=require('node:timers');
const {performance}=require('node:perf_hooks');
const {createPauseBoundary}=require('./pmjs-parent-session.cjs');
const wait=ms=>new Promise(r=>timers.setTimeout(r,ms));
async function until(fn,timeout=3000){const end=performance.now()+timeout;while(!fn()&&performance.now()<end)await wait(10);assert.ok(fn(),'condition timeout');}
async function main(){
 const runner=process.argv[2],helper=path.join(runner,'duolite-parent-session.cjs');
 const old=require(helper);let marker=false,commands=[],acks=[],closed=false,held=true;
 const audio={state:'running',suspend(){this.state='suspended';},resume(){this.state='running';}};
 let stopped=false;
 const dispatcher={get stopped(){return stopped;},setParentPaused(v){this.paused=v;},runFrame(cb){assert.ok(!this.paused);return Promise.resolve().then(cb);},enqueue(cb){cb();}};
 const gate=createPauseBoundary({paused:()=>marker,commands:()=>commands.splice(0),ack:v=>acks.push(v),close(){closed=true;}},dispatcher,audio);
 require.cache[require.resolve(helper)].exports={...old,createParentSession:()=>gate};
 const {createGameLoop}=require(path.join(runner,'game-loop.cjs'));
 let pulses=0,frames=0,swaps=0,snapshots=[],clock=[];
 globalThis.__pmjsTick=now=>{clock.push(now);frames++;};
 globalThis.__pmjsRender=()=>{};
 globalThis.__pmjsReceiveInput=i=>snapshots.push(i);
 const native={runtime:{monotonicNow:()=>performance.now(),scheduling:{}},pollEvents(){pulses++;return true;},
  input:{snapshot(){return {keysDown:[],keysPressed:[],keyEvents:[],pointerEvents:[],gamepads:[{connected:true,index:0,instance:1,buttonsDown:held?[0]:[],buttonsPressed:[],axes:[0,0]}]};},consumePressed(){}},
  beginFrame(){},renderFrame(){},swapFrame(){swaps++;}};
 const loop=createGameLoop({native,timing:{uncapped:false,logicHz:60,renderHz:60,renderPeriod:1000/60},settings:{update:()=>false,frameRate:()=>60,isOpen:()=>false,isVisible:()=>false,fpsCounter:()=>false},dispatcher,preparationLifecycle:{complete(){},refreshing:false},diagnostics:{stage(){},observeFrame(){}},memoryReclaimer:{pending:false,poll(){}},setRenderLimit:()=>false,invalidations:{flush(){}}});
 const done=loop.start({width:960,height:540},performance.now());
 try{
  await until(()=>swaps>=2&&acks.includes(false));
  marker=true;await until(()=>acks.at(-1)===true);
  const f=frames,p=pulses,prevClock=clock.at(-1);
  await wait(220);
  assert.equal(frames,f);assert.ok(pulses>p);assert.equal(audio.state,'suspended');
  marker=false;await until(()=>acks.at(-1)===false&&frames>f);
  assert.ok(clock[f]-prevClock<150,'guest clock caught up paused interval');
  assert.equal(snapshots.at(-1).gamepads[0].buttonsDown.length,0);
  held=false;await until(()=>frames>=f+4);held=true;
  await until(()=>snapshots.at(-1).gamepads[0].buttonsDown.includes(0));
  assert.equal(audio.state,'running');
  marker=true;await until(()=>acks.at(-1)===true);
  commands.push('QUIT');await done;
  console.log('PASS actual patched game loop: pause, live host polling, no catch-up, held input release, quit while paused');
 }finally{stopped=true;loop.cancel();loop.disposeCounter();}
 assert.ok(closed);
}
main().catch(e=>{console.error(e);process.exitCode=1;});
