"""Read-only QA against the actual published Beta74 userspace.
Input files are ignored workspace copies of authorized public release assets.
No bootable image, installation, device writes, or qualification marker.
"""
from pathlib import Path
import hashlib, shutil, subprocess, tarfile, tempfile
HERE=Path(__file__).resolve().parent
QA=HERE.parent/".duolite-qa"
ABI=QA/"abi-beta74"
UPDATE=ABI/"banana-duolite-rgds-0.8.0.42-beta74.update.tar"
assert hashlib.file_digest(UPDATE.open("rb"),"sha256").hexdigest()=="998dfe5406f1c4e85cddcdfe216208f61d8edcf66b49f6ef685455dbfec3f1e4"
def call(cmd,timeout=120):
    r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
    print(r.stdout,flush=True);r.check_returncode()
with tempfile.TemporaryDirectory(prefix="rpgmp-target-abi-") as temp:
    temp=Path(temp);target=temp/"target";s=temp/"rootfs.squashfs"
    with tarfile.open(UPDATE) as t:
        m=next(x for x in t if x.name.endswith("/rootfs.squashfs"))
        with t.extractfile(m) as f,s.open("xb") as o:shutil.copyfileobj(f,o)
    call(["unsquashfs","-d",str(target),"-no-progress","-no-xattrs","-processors","2",str(s),"lib/*.so*","lib/ld-linux*","usr/lib/*.so*","usr/bin/python3*","usr/lib/python3.14"],180)
    archive=QA/"pmjs-linux-arm64-5569021.tar.gz"
    with archive.open("rb") as f:assert hashlib.file_digest(f,"sha256").hexdigest()=="0395b4d926740196659fcf3f84788dde4ef8cbd13843afc89ec8c8677a280a46"
    with tarfile.open(archive) as t:t.extractall(temp,filter="data")
    pm=temp/"pmjs-linux-arm64"
    libs=":".join(map(str,[target/"lib",target/"usr/lib"]))
    node=["qemu-aarch64","-L",str(target),"-E","LD_LIBRARY_PATH="+str(pm/"lib")+":"+libs,str(pm/"bin/node")]
    call(node+["--version"])
    call(node+[str(pm/"share/pmjs/tools/package-self-test.cjs"),str(pm)])
    call(["qemu-aarch64","-L",str(target),"-E","LD_LIBRARY_PATH="+libs,"-E","PYTHONHOME="+str(target/"usr"),str(target/"usr/bin/python3.14"),"-c","import tomllib, hashlib, pathlib; print('PASS target Python 3.14 stdlib')"])
    ui=QA/"duo-ui-qa/ui"
    systems=QA/"duo-beta74/system/rootfs/etc/banana/systems.conf"
    test=temp/"data";test.mkdir();(test/"roms").mkdir()
    script="rpgpanel mvmz fixture; rpgmenutop 0; rpgmenuassert 0 0; rpgkey down f none; rpgkey up f none; rpgmenuassert 1 1; rpgmenukey a; rpgmenuassert 0 0; rpgkey down f none; rpgkey up f none; rpgmenuassert 1 1; rpgmenukey b; rpgmenuassert 0 0; rpgkey down f none; rpgkey down start quit; rpgkey up start none; rpgkey up f none; rpgmenuassert 0 0"
    for sz in ("640x480","1024x768"):
        call(["qemu-aarch64","-L",str(target),"-E","LD_LIBRARY_PATH="+libs,str(ui/"banana-ui"),"--headless",str(test/(sz+"-")),"--assets",str(ui/"assets"),"--data",str(test),"--roms",str(test/"roms"),"--systems",str(systems),"--size",sz,"--script",script],90)
        print("PASS Beta74 actual userspace ARM64 frontend",sz,flush=True)
