"""Dry-run exact firmware patch and compile real scanner/header against host C++."""
from pathlib import Path
import tempfile, shutil, subprocess
here=Path(__file__).resolve().parent
base=here.parent/".duolite-qa/duo-beta74"
with tempfile.TemporaryDirectory(prefix="rpgmp-ui-") as d:
    root=Path(d)/"src"
    shutil.copytree(base,root)
    subprocess.run(["patch","--batch","-p1","-d",str(root),"-i",str(here/"duo-beta74-mvmz-integration.patch")],check=True)
    shutil.copyfile(here/"duo-mvmz-owner.h",root/"ui/src/duo-mvmz-owner.h")
    out=Path(d)/"test"
    subprocess.run(["g++","-std=c++17","-Wall","-Wextra","-Werror","-I",str(root/"ui/src"),str(here/"test-duo-scanner.cpp"),"-o",str(out)],check=True)
    subprocess.run([str(out)],check=True)
    print("PASS exact Beta74 patch application and scanner compilation (full UI build pending)")
