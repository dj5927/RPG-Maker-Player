// Only harmless scratch descriptor is passed to a child in this test.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const cp=require('node:child_process');
const {inheritedLeaseOptions}=require('./pmjs-parent-fd.cjs');
const plain=inheritedLeaseOptions({A:'1'});
assert.deepEqual(plain.stdio,['inherit','pipe','pipe','ipc']);
assert.equal(plain.env.A,'1');
assert.throws(()=>inheritedLeaseOptions({BANANA_DUO_MVMZ_SESSION:'duolite-mvmz-owner-v1'}),/owner identity/);
const env={BANANA_TOP:'DSI-1',BANANA_BOTTOM:'DP-1',BANANA_TOP_ROTATION:'270'};
assert.throws(()=>inheritedLeaseOptions({...env,BANANA_DRM_LEASE_FD:'2'}),/invalid/);
assert.throws(()=>inheritedLeaseOptions({...env,BANANA_DRM_LEASE_FD:'4;echo hello'}),/identity/);
const fd=fs.openSync('/dev/null','r');
try {
  assert.throws(()=>inheritedLeaseOptions({...env,BANANA_DRM_LEASE_FD:String(fd)}),/not an inherited DRM/);
  // Production function is called with a fake stat *only inside this isolated
  // unit test*; the actual FD points to /dev/null, not a graphics device.
  const mapped=inheritedLeaseOptions({...env,BANANA_DRM_LEASE_FD:String(fd)},()=>({isCharacterDevice:()=>true,rdev:226<<8}));
  assert.equal(mapped.stdio[4],fd);
  assert.equal(mapped.env.BANANA_DRM_LEASE_FD,'4');
  const child=cp.spawnSync('/usr/bin/python3',['-c','import os,stat; assert stat.S_ISCHR(os.fstat(4).st_mode); assert os.environ["BANANA_DRM_LEASE_FD"]=="4"'],{stdio:['ignore','pipe','pipe','ignore',mapped.stdio[4]],env:{...process.env,...mapped.env}});
  assert.equal(child.status,0);
} finally {fs.closeSync(fd)}
console.log('PASS inherited child descriptor transfer without accessing DRM');
