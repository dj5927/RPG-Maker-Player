// Candidate for a qualified Duo Lite parent owner; no direct DRM or device opens.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const host = process;
const signature = 'duolite-mvmz-owner-v1';
const flags = fs.constants;

function checkedStat(file, kind, owner, allowAbsent=false) {
  let st;
  try { st=fs.lstatSync(file); }
  catch (e) { if(allowAbsent && e.code==='ENOENT') return null; throw e; }
  if (!st[kind]() || st.uid!==owner || (st.mode&0o777)!==0o600)
    throw new Error('invalid parent control file: '+path.basename(file));
  return st;
}
function createControl(marker, fifo, owner=0) {
  // An existing parent FIFO must be the exact root-owned endpoint, not a link.
  checkedStat(fifo,'isFIFO',owner);
  const fd=fs.openSync(fifo,flags.O_RDONLY|flags.O_NONBLOCK|flags.O_NOFOLLOW);
  const st=fs.fstatSync(fd);
  if(!st.isFIFO()||st.uid!==owner||(st.mode&0o777)!==0o600) {
    fs.closeSync(fd); throw new Error('invalid opened parent FIFO');
  }
  let pending='',closed=false;
  return {
    paused() {
      const s=checkedStat(marker,'isFile',owner,true);
      if(s && s.size!==0) throw new Error('invalid pause marker length');
      return !!s;
    },
    commands() {
      const b=Buffer.alloc(1024), result=[];
      for(let i=0;i<4;i++) {
        let n;
        try { n=fs.readSync(fd,b,0,b.length,null); }
        catch(e) { if(e.code==='EAGAIN'||e.code==='EWOULDBLOCK')break; throw e; }
        if(!n)break;
        pending+=b.subarray(0,n).toString('ascii');
        if(pending.length>4096) throw new Error('parent control overflow');
        let at;
        while((at=pending.indexOf('\n'))>=0) {
          const c=pending.slice(0,at).trim();
          pending=pending.slice(at+1);
          if(c==='QUIT'||c==='RESET')result.push(c);
        }
      }
      return result;
    },
    ack(paused) {
      const ack=marker+'.ack';
      checkedStat(ack,'isFile',owner,true);
      const tmp=ack+'.'+crypto.randomBytes(8).toString('hex');
      let w;
      try {
        w=fs.openSync(tmp,flags.O_WRONLY|flags.O_CREAT|flags.O_EXCL|flags.O_NOFOLLOW,0o600);
        const ss=fs.fstatSync(w);
        if (!ss.isFile()||ss.uid!==owner||(ss.mode&0o777)!==0o600)throw new Error('invalid ack file');
        fs.writeFileSync(w,paused?'paused\n':'running\n');
        fs.closeSync(w); w=undefined;
        fs.renameSync(tmp,ack);
      } finally {
        if(w!==undefined)fs.closeSync(w);
        try {fs.unlinkSync(tmp);}catch(e){if(e.code!=='ENOENT')throw e;}
      }
    },
    close(){if(!closed){closed=true;fs.closeSync(fd);}}
  };
}
function resolveParent(env=host.env, ppid=host.ppid, uid=host.getuid?.()) {
  if (env.BANANA_DUO_MVMZ_SESSION===undefined) return null;
  const parent=String(ppid);
  if(![signature,'duolite-mvmz-owner-test-v1'].includes(env.BANANA_DUO_MVMZ_SESSION)||uid!==0||ppid<2||
     env.BANANA_MVMZ_PARENT_PID!==parent||
     env.BANANA_SA_PAUSE_FILE!=='/run/banana/rpg-pause-'+parent||
     env.BANANA_RA_CMD!=='/run/banana/retroarch.cmd'||
     env.BANANA_DRM_LEASE_FD!=='4'||env.BANANA_TOP!=='DSI-1'||
     env.BANANA_BOTTOM!=='DP-1'||env.BANANA_TOP_ROTATION!=='270')
     throw new Error('MVMZ parent session identity mismatch');
  return {marker:env.BANANA_SA_PAUSE_FILE,fifo:env.BANANA_RA_CMD};
}
function createPauseBoundary(control, dispatcher, audioClock) {
  if(!dispatcher||typeof dispatcher.setParentPaused!=='function'||
     !audioClock||typeof audioClock.suspend!=='function'||typeof audioClock.resume!=='function')
    throw new Error('MVMZ parent pause requires scheduler and RPG audio clock');
  let paused=false, ownsAudio=false, runningAck=true, pauseAck=false;
  return {
    poll() {
      const wanted=control.paused();
      if(wanted!==paused) {
        if(wanted) {
          ownsAudio=audioClock.state==='running';
          if(ownsAudio)audioClock.suspend();
          if(audioClock.state!=='suspended')throw new Error('MVMZ audio did not suspend');
          dispatcher.setParentPaused(true);
          paused=true;pauseAck=true;runningAck=false;
        } else {
          if(ownsAudio)audioClock.resume();
          if(ownsAudio&&audioClock.state!=='running')throw new Error('MVMZ audio did not resume');
          ownsAudio=false;
          dispatcher.setParentPaused(false);
          paused=false;runningAck=true;pauseAck=false;
        }
      }
      return paused;
    },
    captured(){if(paused&&pauseAck){control.ack(true);pauseAck=false;}},
    presented(){if(!paused&&runningAck){control.ack(false);runningAck=false;}},
    commands(){return control.commands();},
    close(){control.close();}
  };
}
function createParentSession(dispatcher) {
  const parent=resolveParent();
  if(!parent)return null;
  const control=createControl(parent.marker,parent.fifo);
  try{return createPauseBoundary(control,dispatcher,globalThis.PMJS?.rpgmaker?.audio?.clock);}
  catch(e){control.close();throw e;}
}
module.exports={createControl,resolveParent,createPauseBoundary,createParentSession};
