"""Build a local unqualified candidate root tree from pinned release input.
No device writes, no firmware composition, no qualification markers, no OTA.
"""
from pathlib import Path
import argparse, hashlib, json, shutil, subprocess, tarfile
HERE=Path(__file__).resolve().parent
QA=HERE.parent/".duolite-qa"
PIN="0395b4d926740196659fcf3f84788dde4ef8cbd13843afc89ec8c8677a280a46"
def digest(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def stage(out):
    archive=QA/"pmjs-linux-arm64-5569021.tar.gz"
    if digest(archive)!=PIN:raise ValueError("PMJS release hash mismatch")
    # Must be a new local scratch directory, never a device, firmware root or
    # an existing checkout.
    out=out.resolve()
    if not out.is_relative_to(QA.resolve()) or out==QA.resolve() or out.exists():
        raise ValueError("candidate output must be a new subdirectory of local QA")
    out.mkdir()
    source=out/"upstream"
    source.mkdir()
    with tarfile.open(archive) as tar:tar.extractall(source,filter="data")
    pm=source/"pmjs-linux-arm64"
    info=json.loads((pm/"build-info.json").read_text())
    files={p.relative_to(pm).as_posix():p for p in pm.rglob("*") if p.is_file()}
    names=sorted(set(files)-{"build-info.json"},key=lambda n:n.encode("utf8"))
    if "files" in info and set(names)!=set(info["files"]):raise ValueError("upstream payload inventory differs")
    checksum=hashlib.sha256()
    for name in names:
        f=files[name]
        sha=digest(f)
        checksum.update((name+"\0"+sha+"\0"+str(f.stat().st_size)+"\n").encode("utf8"))
        if "files" in info and sha!=info["files"][name]["sha256"]:raise ValueError("upstream file hash mismatch: "+name)
    if info.get("payloadSha256")!=checksum.hexdigest():raise ValueError("upstream aggregate payload hash mismatch")
    if any(p.name.startswith(("libSDL","libEGL","libGLES")) for p in (pm/"lib").iterdir()):
        raise ValueError("candidate must use firmware-provided SDL/EGL/GLES")
    root=out/"root"
    target=root/"usr/lib/banana/rpg/pmjs"
    target.parent.mkdir(parents=True)
    shutil.move(pm,target)
    src=target/"share/pmjs"
    for patch in ("pmjs-supervisor-lease.patch","pmjs-parent-pause.patch"):
        subprocess.run(["patch","--batch","--forward","-p1","-d",str(src),"-i",str(HERE/patch)],check=True)
    shutil.copyfile(HERE/"pmjs-parent-fd.cjs",src/"runner/process/duolite-parent-fd.cjs")
    shutil.copyfile(HERE/"pmjs-parent-session.cjs",src/"runner/duolite-parent-session.cjs")
    player=root/"usr/lib/banana/rpg/duolite"
    player.mkdir()
    for name in ("player.py","pmjs_adapter.py","pmjs_owner.py","rgss_profile.py","README.md","patches.example.json"):
        shutil.copyfile(HERE/name,player/name)
    launcher=root/"usr/libexec/banana/run-mvmz-duolite"
    launcher.parent.mkdir(parents=True)
    shutil.copyfile(HERE/"run-mvmz-duolite",launcher)
    launcher.chmod(0o755)
    receipt={"schema":1,"kind":"development-candidate-not-qualified","upstream_archive_sha256":PIN,
             "source_baseline":"v0.8.0.42-beta74","external_runtime_libraries":["libSDL2-2.0.so.0","libEGL.so.1","libGLESv2.so.2"],
             "files":{p.relative_to(root).as_posix():{"sha256":digest(p),"size":p.stat().st_size,"mode":p.stat().st_mode&0o777} for p in sorted(root.rglob("*")) if p.is_file()}}
    (out/"candidate-manifest.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print("candidate",out,"files",len(receipt["files"]),"bytes",sum(f["size"] for f in receipt["files"].values()))
    assert not (root/"etc/banana/duolite-mvmz-owner-qualified").exists()
if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("out",type=Path)
    stage(ap.parse_args().out)
