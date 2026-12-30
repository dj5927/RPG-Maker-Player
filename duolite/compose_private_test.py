#!/usr/bin/env python3
"""Compose a local-only expendable SD test image; never a device or OTA."""
from pathlib import Path
import argparse,hashlib,json,os,runpy,shutil,subprocess,tarfile,tempfile,uuid
HERE=Path(__file__).resolve().parent
QA=HERE.parent/".duolite-qa"
PIN="998dfe5406f1c4e85cddcdfe216208f61d8edcf66b49f6ef685455dbfec3f1e4"
PARTS=((32768,524288),(557056,2097152),(2654208,2097152))
SIZE=((PARTS[2][0]+PARTS[2][1]+33+7)//8*8)*512
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def call(*args):subprocess.run([str(a) for a in args],check=True)
def regular(p):
    if p.resolve()!=p or not p.is_file() or p.is_symlink():raise ValueError("expected canonical regular local file: "+str(p))
    return p
def marker(p,value):
    if p.is_symlink() or not p.is_file() or p.read_text()!=value+"\n":raise ValueError("unexpected marker: "+str(p))
def compose(stage,ui,out):
    stage=stage.resolve();ui=regular(ui.resolve());out=out.resolve()
    if not out.is_relative_to(QA.resolve()) or out==QA.resolve() or out.exists():raise ValueError("choose new local QA output")
    if os.getuid()!=0 or shutil.disk_usage(tempfile.gettempdir()).free<8*1024**3:raise ValueError("root and 8 GiB free Linux scratch required to preserve metadata")
    if shutil.disk_usage(out.parent).free<3*1024**3:raise ValueError("need 3 GiB for local image")
    data=json.loads(regular(stage/"candidate-manifest.json").read_text())
    if data.get("kind")!="development-candidate-not-qualified":raise ValueError("invalid stage")
    overlay=stage/"root";files={p.relative_to(overlay).as_posix():p for p in overlay.rglob("*") if p.is_file()}
    if set(files)!=set(data["files"]):raise ValueError("stage inventory differs")
    for name,row in data["files"].items():
        p=regular(files[name])
        if digest(p)!=row["sha256"] or p.stat().st_size!=row["size"]:raise ValueError("changed stage file "+name)
    source=regular(QA/"abi-beta74/banana-duolite-rgds-0.8.0.42-beta74.update.tar")
    if digest(source)!=PIN:raise ValueError("wrong public Beta74")
    board=QA/"duo-ui-qa/buildroot/board/duolite"
    out.mkdir()
    with tempfile.TemporaryDirectory(prefix="rpgmp-private-sd-") as tmp:
        work=Path(tmp);root=work/"root";boot=work/"boot.vfat";old=work/"source";old.mkdir()
        with tarfile.open(source) as t:
            for name in ("Image","sm6125-retroid-pocket-duo-lite.dtb","rootfs.squashfs"):
                m=t.getmember("banana-duolite-rgds-0.8.0.42-beta74.update/"+name)
                if not m.isfile():raise ValueError("bad firmware file type")
                with t.extractfile(m) as f,(old/name).open("xb") as o:shutil.copyfileobj(f,o)
        call("unsquashfs","-d",root,"-no-progress","-processors","2",old/"rootfs.squashfs")
        etc=root/"etc/banana";marker(etc/"board","duolite");marker(etc/"update-family","duolite-rgds-v1")
        marker(etc/"owner-local-test-only","duolite-owner-local-sd-test-not-ota-v1.0")
        if os.path.lexists(etc/"update-enabled") or os.path.lexists(etc/"duolite-mvmz-owner-qualified"):raise ValueError("test may not enable OTA or claim qualification")
        for name,p in files.items():
            dst=root/name
            if os.path.lexists(dst):raise ValueError("overlay collision "+name)
            for a in dst.parents:
                if a==root:break
                if a.is_symlink() or (a.exists() and not a.is_dir()):raise ValueError("overlay path conflict")
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,dst);dst.chmod(0o755 if data["files"][name]["mode"]&0o111 else 0o644);os.chown(dst,0,0)
        old_ui=regular(root/"usr/bin/banana-ui");original_hash=digest(old_ui)
        shutil.copyfile(ui,old_ui);old_ui.chmod(0o755);os.chown(old_ui,0,0)
        test=etc/"duolite-mvmz-owner-test"
        with test.open("x") as f:f.write("duolite-mvmz-owner-test-v1\n")
        test.chmod(0o644);os.chown(test,0,0)
        squash=work/"rootfs.squashfs"
        call("mksquashfs",root,squash,"-noappend","-no-progress","-processors","2","-comp","lz4","-b","131072")
        if squash.stat().st_size>PARTS[1][1]*512:raise ValueError("root exceeds 1 GiB")
        ids=[str(uuid.uuid4()) for _ in range(3)]
        with boot.open("xb") as f:f.truncate(PARTS[0][1]*512)
        call("mkfs.vfat","-a","-F","16","-S","512","-s","8","-R","8","-r","512","-n","BANANA-BOOT",boot)
        for n in ("::/dtbs","::/dtbs/qcom","::/loader","::/loader/entries"):call("mmd","-i",boot,n)
        conf=work/"banana.conf";conf.write_text((board/"banana.conf").read_text().replace("@DUO_ROOT_A@",ids[1]))
        for p,n in ((old/"Image","::/Image"),(old/"sm6125-retroid-pocket-duo-lite.dtb","::/dtbs/qcom/sm6125-retroid-pocket-duo-lite.dtb"),(conf,"::/loader/entries/banana.conf")):call("mcopy","-i",boot,p,n)
        raw=work/"private.img"
        with raw.open("xb") as f:f.truncate(SIZE)
        args=["sgdisk","--clear","--set-alignment=1"]
        for i,(start,n) in enumerate(PARTS,1):
            args += [f"--new={i}:{start}:{start+n-1}",f"--typecode={i}:"+("0700" if i==1 else "8300"),f"--change-name={i}:"+("boot" if i==1 else "banana-root-a" if i==2 else "banana-root-b"),f"--partition-guid={i}:{ids[i-1]}"]
        call(*args,"--attributes=1:set:2","--attributes=1:set:63",raw)
        with raw.open("r+b") as f:
            for (start,n),p in zip(PARTS,(boot,squash,squash)):
                f.seek(start*512)
                with p.open("rb") as i:shutil.copyfileobj(i,f)
        proof=subprocess.check_output(["python3",str(board/"verify-duolite-ab.py"),"verify",str(raw),str(squash)],text=True)
        print(proof,flush=True)
        verifier=runpy.run_path(str(board/"verify-duolite-ab.py"))
        with verifier["local"](raw) as f: observed_ids=verifier["layout"](f)
        boot_check=work/"boot-check";boot_check.mkdir()
        boot_proof=verifier["verify_boot"](raw,observed_ids,boot_check)
        for name,source_name in (("Image","Image"),("dtbs/qcom/sm6125-retroid-pocket-duo-lite.dtb","sm6125-retroid-pocket-duo-lite.dtb")):
            if boot_proof[name]["sha256"]!=digest(old/source_name):raise ValueError("boot asset changed")
        print("PASS FAT16 and exact boot assets",flush=True)
        final=out/"BananaOS-DuoLite-Beta74-RPGMP-PRIVATE-TEST.img.gz"
        with final.open("xb") as f:subprocess.run(["gzip","-1","-c",str(raw)],stdout=f,check=True)
        call("python3",board/"verify-duolite-ab.py","verify",raw,squash,"--gzip",final)
        receipt={"format":"duolite-rpgmp-private-sd-test-v1","public_baseline_sha256":PIN,"physical_boot_verified":False,"ota_enabled":False,"public_distribution_approved":False,"original_ui_sha256":original_hash,"candidate_ui_sha256":digest(ui),"rootfs_sha256":digest(squash),"rootfs_bytes":squash.stat().st_size,"image_sha256":digest(final),"image_bytes":final.stat().st_size,"verification":json.loads(proof),"boot":boot_proof}
        (out/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
        (out/"PRIVATE-TEST-ONLY.txt").write_text("Duo Lite external expendable SD test only. Keep original SD intact. No physical boot proof, OTA or public distribution. Write raw disk image with verification. Game files not included.\n")
        print("private SD test image:",final,receipt["image_bytes"],receipt["image_sha256"],flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stage",type=Path);p.add_argument("ui",type=Path);p.add_argument("out",type=Path)
    a=p.parse_args();compose(a.stage,a.ui,a.out)
