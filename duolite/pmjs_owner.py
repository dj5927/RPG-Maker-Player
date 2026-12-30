"""Gate for a future qualified Banana parent session, not a device installer."""
from pathlib import Path
import os, stat
import player

BOARD=Path("/etc/banana/board")
FAMILY=Path("/etc/banana/update-family")
QUALIFIED=Path("/etc/banana/duolite-mvmz-owner-qualified")
RUNTIME=Path("/usr/lib/banana/rpg/pmjs/bin/pmjs")
SIGNATURE="duolite-mvmz-owner-v1"
TEST_SIGNATURE="duolite-mvmz-owner-test-v1"

def exact_environment(env,pid):
    if env.get("BANANA_DUO_MVMZ_SESSION") not in (SIGNATURE,TEST_SIGNATURE):raise player.Refused("invalid MV/MZ session")
    expected={"BANANA_SA_PAUSE_FILE":f"/run/banana/rpg-pause-{pid}",
        "BANANA_RA_CMD":"/run/banana/retroarch.cmd","BANANA_TOP":"DSI-1","BANANA_BOTTOM":"DP-1",
        "BANANA_TOP_ROTATION":"270","BANANA_TOUCH_TOP":"4a88000.i2c","BANANA_TOUCH":"4c80000.i2c",
        "SDL_VIDEODRIVER":"offscreen","SDL_BANANA_PANELS":"top","SDL_BANANA_TOP":"DSI-1"}
    if any(env.get(k)!=v for k,v in expected.items()):
        raise player.Refused("native parent contract does not match")
    raw=env.get("BANANA_DRM_LEASE_FD","")
    if not raw.isascii() or not raw.isdecimal() or not 3<=int(raw)<=99999999:
        raise player.Refused("invalid inherited display descriptor")
    return int(raw)

def immutable_marker(path,expected):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022:
            raise player.Refused("unsafe firmware marker")
        if not os.fstatvfs(fd).f_flag&os.ST_RDONLY:
            raise player.Refused("firmware marker is not immutable")
        if os.read(fd,128)!=expected.encode()+b"\n":
            raise player.Refused("wrong firmware marker")
    finally:os.close(fd)

def require_owner(game,data,binary):
    if game.native or data!=Path("/data") or binary!=RUNTIME or not binary.is_file():
        raise player.Refused("wrong runtime, board data root or game engine")
    if os.getuid()!=0: raise player.Refused("parent owner identity missing")
    immutable_marker(BOARD,"duolite")
    immutable_marker(FAMILY,"duolite-rgds-v1")
    session=os.environ.get("BANANA_DUO_MVMZ_SESSION")
    if session==TEST_SIGNATURE:
        if os.path.lexists("/etc/banana/update-enabled"):raise player.Refused("test-only image may not enable OTA")
        immutable_marker(Path("/etc/banana/owner-local-test-only"),"duolite-owner-local-sd-test-not-ota-v1.0")
        immutable_marker(Path("/etc/banana/duolite-mvmz-owner-test"),TEST_SIGNATURE)
    elif session==SIGNATURE:immutable_marker(QUALIFIED,SIGNATURE)
    else:raise player.Refused("unknown owner session")
    fd=exact_environment(os.environ,os.getpid())
    st=os.fstat(fd)
    if not stat.S_ISCHR(st.st_mode) or os.major(st.st_rdev)!=226:
        raise player.Refused("not an inherited DRM descriptor")
    if not os.get_inheritable(fd):
        raise player.Refused("display descriptor cannot survive exec")
    # Actual upper lease topology is checked by the existing read-only firmware
    # probe before this entry point. The wrapper and runtime must be immutable.
    if not os.statvfs(binary).f_flag&os.ST_RDONLY:
        raise player.Refused("runtime must be from the qualified system image")
