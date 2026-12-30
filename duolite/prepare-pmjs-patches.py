"""Generate a source diff against the pinned official PMJS archive, never patch live firmware."""
from pathlib import Path
import difflib, hashlib, tarfile
ROOT=Path(__file__).resolve().parent
archive=ROOT.parent/".duolite-qa/pmjs-linux-arm64-5569021.tar.gz"
assert hashlib.sha256(archive.read_bytes()).hexdigest()=="0395b4d926740196659fcf3f84788dde4ef8cbd13843afc89ec8c8677a280a46"
def change(s, old, new):
    assert s.count(old)==1, old
    return s.replace(old,new)
def scheduler(s):
    s=change(s,"var scheduled = null, stopped = false, rendering = false, frame = null;",
      "var scheduled = null, stopped = false, rendering = false, frame = null;\n  var parentPaused = false, parentPausedAt = 0;")
    s=change(s,"if (!stopped && scheduled === null)", "if (!stopped && !parentPaused && scheduled === null)")
    s=change(s,"    if (stopped) return;\n    // Bound resource", "    if (stopped || parentPaused) return;\n    // Bound resource")
    s=change(s,"  PMJS.tasks = {","""  function setParentPaused(value) {
    if (stopped || value === parentPaused) return;
    if (value && (rendering || frame)) throw new Error('pause must be applied at a frame boundary');
    parentPaused = value;
    if (value) {
      parentPausedAt = performance.now();
      if (scheduled !== null) host.clearImmediate(scheduled);
      if (timerWake !== null) host.clearTimeout(timerWake);
      scheduled = timerWake = null;
    } else {
      var elapsed = Math.max(0, performance.now() - parentPausedAt);
      timers.forEach(function(timer) { timer.deadline += elapsed; });
      armTimers(); wake();
    }
  }
  PMJS.tasks = {
    setParentPaused: setParentPaused,""")
    s=change(s,"        if (stopped) return;\n        runningTask = true;", """        if (stopped) return;
        if (parentPaused) {
          enqueue(function() { runGuest('node', callback, undefined, args); }, { errorMode: 'uncaught' });
          return;
        }
        runningTask = true;""")
    s=change(s,"    if (stopped) return;\n    var deadline = Infinity;", "    if (stopped || parentPaused) return;\n    var deadline = Infinity;")
    s=change(s,"    timerWake = null;\n    var now = performance.now(), due = [];", "    timerWake = null;\n    if (stopped || parentPaused) return;\n    var now = performance.now(), due = [];")
    s=change(s,"deadline: performance.now() + delay, interval:", "deadline: (parentPaused ? parentPausedAt : performance.now()) + delay, interval:")
    return s
def game_loop(s):
    s=change(s,"const { createInputFilter } = require('./settings.cjs');", """const { createInputFilter } = require('./settings.cjs');
const { createParentSession } = require('./duolite-parent-session.cjs');""")
    s=change(s,"  let startupError;", "  let startupError, parentSession;")
    s=change(s,"    const filterInput = createInputFilter();","    const filterInput = createInputFilter();\n    parentSession = createParentSession(dispatcher);\n    let parentCaptured=false, parentPausedAt=0, parentTimeOffset=0;")
    s=change(s,"        if (preparationLifecycle.refreshing) { schedule(); return; }","        if (preparationLifecycle.refreshing) { schedule(); return; }")
    s=change(s,"          let windowState;", """          if (parentSession) {
            const commands = parentSession.commands();
            if(commands.includes('QUIT')) { invalidations.flush(true); resolve(); return; }
            if(commands.includes('RESET') && native.runtime.reload()) return;
            if(parentSession.poll()) {
              const neutral = filterInput(native.input.snapshot(), true);
              native.input.consumePressed();
              if(!parentCaptured) {
                parentPausedAt=performance.now();
                if(typeof globalThis.__pmjsReceiveInput === 'function')globalThis.__pmjsReceiveInput(neutral);
              }
              parentCaptured=true;
              parentSession.captured();
              // Keep native events and host heartbeat alive, without a guest logic or render tick.
              deadline = timing.uncapped ? 0 : native.runtime.monotonicNow() + timing.renderPeriod;
              immediateFrame=false;
              frameHandle=hostSetTimeout(tick, 20);
              return;
            }
            if(parentCaptured) {
              parentCaptured=false;
              parentTimeOffset+=Math.max(0,performance.now()-parentPausedAt);
              deadline=timing.uncapped?0:native.runtime.monotonicNow()+timing.renderPeriod;
            }
          }
          let windowState;""")
    s=change(s,"          const now = performance.now();", "          const now = performance.now();\n          const guestNow = now - parentTimeOffset;")
    s=change(s,"globalThis.__pmjsTick(now)","globalThis.__pmjsTick(guestNow)")
    s=change(s,"globalThis.__pmjsRender(now)","globalThis.__pmjsRender(guestNow)")
    s=change(s,"              native.swapFrame();","              native.swapFrame();\n              parentSession?.presented();")
    s=change(s,"    cancel() { cancelFrameSchedule?.(); }","    cancel() { cancelFrameSchedule?.(); parentSession?.close(); }")
    return s
def mv_loop(s):
    s=change(s,"function afterServices()", "function afterServices(now)")
    s=change(s,"SceneManager.ticker, [performance.now()]", "SceneManager.ticker, [now]")
    return s
with tarfile.open(archive) as t:
    out=[]
    for name, transform in [("js/pmjs-web/scheduler.js",scheduler),("runner/game-loop.cjs",game_loop),("js/pmjs-mv/main-loop.js",mv_loop)]:
        old=t.extractfile("pmjs-linux-arm64/share/pmjs/"+name).read().decode()
        new=transform(old)
        out.extend(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),"a/"+name,"b/"+name))
(ROOT/"pmjs-parent-pause.patch").write_text("".join(out),encoding="utf8")
