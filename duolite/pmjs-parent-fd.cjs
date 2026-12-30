// Duo Lite child display descriptor hand-off. No card opens or modesets.
// Source adaptation for the pinned PMJS supervisor, not a device launcher.
'use strict';
const fs = require('node:fs');

function inheritedLeaseOptions(environment, fstat = fs.fstatSync) {
  const stdio = ['inherit', 'pipe', 'pipe', 'ipc'];
  const env = {...environment};
  const raw = env.BANANA_DRM_LEASE_FD;
  const managed = env.BANANA_DUO_MVMZ_SESSION !== undefined;
  if (managed) {
    if (!['duolite-mvmz-owner-v1','duolite-mvmz-owner-test-v1'].includes(env.BANANA_DUO_MVMZ_SESSION) ||
        process.getuid?.() !== 0 ||
        env.BANANA_SA_PAUSE_FILE !== '/run/banana/rpg-pause-'+process.pid ||
        env.BANANA_RA_CMD !== '/run/banana/retroarch.cmd' || !raw)
      throw new Error('MVMZ supervisor owner identity mismatch');
    env.BANANA_MVMZ_PARENT_PID = String(process.pid);
  }
  if (raw === undefined || raw === '') return {stdio, env};

  // Only the already-qualified upper-panel route can pass its lease down.
  // An outer native launch must still verify the actual DRM lease via the
  // firmware's existing read-only display probe before executing PMJS.
  if (env.BANANA_TOP !== 'DSI-1' || env.BANANA_BOTTOM !== 'DP-1' ||
      env.BANANA_TOP_ROTATION !== '270' ||
      !/^[1-9][0-9]{0,7}$/.test(raw)) {
    throw new Error('Duo Lite display lease identity missing');
  }
  const fd = Number(raw);
  if (!Number.isSafeInteger(fd) || fd < 3) throw new Error('invalid inherited display descriptor');
  const st = fstat(fd);
  // Linux DRM primary/render nodes are character devices with major 226.
  // This is only a sanity check, not a substitute for actual lease probing.
  const major = Number((BigInt(st.rdev) >> 8n) & 0xfffn);
  if (!st.isCharacterDevice() || major !== 226) throw new Error('not an inherited DRM character descriptor');
  // Node fork normally forwards only stdio+IPC. Child index 4 is deliberately
  // allocated and the environment points to that *same* inherited descriptor.
  stdio.push(fd);
  env.BANANA_DRM_LEASE_FD = '4';
  return {stdio, env};
}
module.exports = {inheritedLeaseOptions};
