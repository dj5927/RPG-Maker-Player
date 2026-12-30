"""ARM64 PMJS owner-candidate tests. Never run device or game code."""
from pathlib import Path
import hashlib, os, shutil, subprocess, tarfile, tempfile
repo=Path(__file__).resolve().parent.parent
archive=repo/".duolite-qa/pmjs-linux-arm64-5569021.tar.gz"
assert hashlib.sha256(archive.read_bytes()).hexdigest()=="0395b4d926740196659fcf3f84788dde4ef8cbd13843afc89ec8c8677a280a46"
def call(cmd,timeout=120):
    result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
    print(result.stdout,flush=True)
    result.check_returncode()
with tempfile.TemporaryDirectory(prefix="rpgmp-owner-") as scratch:
    with tarfile.open(archive) as t:t.extractall(scratch,filter="data")
    pm=Path(scratch)/"pmjs-linux-arm64"
    src=pm/"share/pmjs"
    node=["qemu-aarch64","-L","/usr/aarch64-linux-gnu","-E","LD_LIBRARY_PATH="+str(pm/"lib")+":/usr/lib/aarch64-linux-gnu",
          "-E","SDL_VIDEODRIVER=offscreen","-E","PMJS_WINDOW_SIZE=960x540","-E","SDL_AUDIODRIVER=dummy","-E","LIBGL_ALWAYS_SOFTWARE=1","-E","EGL_PLATFORM=surfaceless",str(pm/"bin/node")]
    call(node+[str(src/"tools/package-self-test.cjs"),str(pm),"--graphics"],180)
    for patch in ("pmjs-supervisor-lease.patch","pmjs-parent-pause.patch"):
        call(["patch","-p1","-d",str(src),"-i",str(repo/"duolite"/patch)])
    shutil.copyfile(repo/"duolite/pmjs-parent-fd.cjs",src/"runner/process/duolite-parent-fd.cjs")
    shutil.copyfile(repo/"duolite/pmjs-parent-session.cjs",src/"runner/duolite-parent-session.cjs")
    for path in ("runner/process/supervisor.cjs","runner/game-loop.cjs","js/pmjs-web/scheduler.js","js/pmjs-mv/main-loop.js"):
        call(node+["--check",str(src/path)])
    call(node+[str(repo/"duolite/test-parent-fd.cjs")])
    call(node+[str(repo/"duolite/test-parent-session.cjs"),str(src/"js/pmjs-web/scheduler.js")])
    call(node+[str(repo/"duolite/test-owner-game-loop.cjs"),str(src/"runner")])
    call(node+[str(repo/"duolite/test-native-audio.cjs"),str(pm/"lib/pmjs_native.node")],180)
