"""PMJS's supported pre-bootstrap plugin interceptor adapter.

Generated files contain only local, user-provided plugin source and are never
included in this repository or firmware distribution.
"""
import hashlib
import json
import os
import tempfile
from pathlib import Path
import player

MAX_TOTAL=4*1024*1024

def source_adapter(game, changes):
    plugins=player.read_plugins(game)["plugins"]
    active={row["name"].casefold():row for row in plugins}
    if len(active)!=len(plugins): raise player.Refused("duplicate active plugin name")
    rows=[];total=0;seen=set()
    for relative, updated in sorted(changes.items()):
        parts=player.rel_parts(relative)
        if len(parts)!=3 or parts[0].casefold()!="js" or parts[1].casefold()!="plugins" or not parts[2].lower().endswith(".js"):
            raise player.Refused("PMJS plugin interceptor cannot patch core or index: "+relative)
        name=parts[2][:-3]
        if name.casefold() not in active or name.casefold() in seen:
            raise player.Refused("PMJS target not a unique active plugin: "+name)
        seen.add(name.casefold())
        original=player.bounded(player.file_at(game.webroot,relative),player.MAX_SCRIPT).decode("utf-8")
        total+=len(original.encode("utf-8"))+len(updated.encode("utf-8"))
        if total>MAX_TOTAL: raise player.Refused("PMJS private adapter exceeds 4 MiB")
        rows.append({"name":name,"path":relative,"original":original,"updated":updated})
    # Explicit adapter placement precedes engine bootstrap. No eval,
    # filesystem override, plugin suppression, remote fetch or command shell.
    return '''"use strict";
(function(){
  var rows = '''+json.dumps(rows,ensure_ascii=True, separators=(",",":"))+''';
  rows.forEach(function(row) {
    PMJS.plugins.interceptLoad(row.name, "rpgmp-duolite", function(next, context) {
      if (String(context.path).replace(/\\\\/g,"/").toLowerCase() !== row.path.toLowerCase())
        return next();
      return next(function(source) {
        if (source !== row.original) throw new Error("RPGMP plugin changed: " + row.name);
        console.log("[RPGMP-PATCH] " + row.name);
        return row.updated;
      });
    });
  });
})();
'''

def runtime_profile(profile):
    """Use only supported PMJS timing and window options, not Quix budgets."""
    opts=profile.get("pmjs",{}) if profile.get("enabled") is True else {}
    if not isinstance(opts,dict) or set(opts)-{"render_hz","window_size","catchup_mode"}:
        raise player.Refused("invalid PMJS profile settings")
    # Reuse the existing 30/60 render preference, never alter authored
    # simulation rate. Quix-only memory/WebGL values are not PMJS options.
    inherited=player.settings(profile)["fps"]
    hz=opts.get("render_hz",inherited)
    window=opts.get("window_size","960x540")
    catchup=opts.get("catchup_mode","burst")
    if type(hz) is not int or hz not in (30,60):raise player.Refused("invalid PMJS render_hz")
    if window not in ("960x540","1280x720","1920x1080"):raise player.Refused("invalid PMJS window_size")
    if catchup not in ("smooth","burst"):raise player.Refused("invalid PMJS catchup_mode")
    return {"PMJS_RENDER_HZ":str(hz),"PMJS_WINDOW_SIZE":window,"PMJS_CATCHUP_MODE":catchup,"PMJS_UNCAPPED":"0"}

def checked_directory(path,data):
    if not path.is_relative_to(data) or path == data:
        raise player.Refused("PMJS directory outside data root")
    for parent in (path,*path.parents):
        if not parent.is_relative_to(data): break
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise player.Refused("unsafe PMJS directory: "+str(parent))
    return path

def prepare(game,data,pmjs,profile):
    if game.native: raise player.Refused("RGSS uses existing MKXP")
    runtime_profile(profile)
    changes=player.patch_texts(game,profile)
    adapter=source_adapter(game,changes)
    cmd=player.pmjs_plan(game,data,pmjs)
    state=checked_directory(Path(cmd[cmd.index("--state")+1]),data)
    save=checked_directory(Path(cmd[cmd.index("--save-root")+1]),data)
    checked_directory(Path(cmd[cmd.index("--asset-cache-root")+1]),data)
    # Preserve an existing legacy save directory and avoid silent split saves.
    legacy=player.locate(game.webroot,"save")
    if legacy and (not legacy.is_dir() or any(legacy.iterdir())):
        raise player.Refused("existing game saves require explicit verified import")
    state.mkdir(parents=True,exist_ok=True)
    save.mkdir(parents=True,exist_ok=True)
    checked_directory(save,data)
    # Older prototype generations were loose files. Preserve them and refuse
    # to silently ignore a user modification before moving to atomic generations.
    legacy_receipt=state/"duolite-managed.json"
    if legacy_receipt.is_symlink():raise player.Refused("unsafe PMJS legacy receipt")
    prior=player.load_json(legacy_receipt) if legacy_receipt.is_file() else {}
    if not isinstance(prior,dict):raise player.Refused("invalid PMJS legacy receipt")
    for name in ("duolite-config.json","duolite-profile.js"):
        p=state/name
        if p.is_symlink() or (p.exists() and (not p.is_file() or prior.get(name)!=player.sha(p))):
            raise player.Refused("user-modified or unowned PMJS config: "+name)
    config_text=json.dumps({"assetPreparation":{"enabled":False}},indent=2)+"\n"
    texts={"duolite-config.json":config_text,"duolite-profile.js":adapter}
    expected={name:hashlib.sha256(value.encode("utf8")).hexdigest() for name,value in texts.items()}
    identity=hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest()
    generations=checked_directory(state/"duolite-generations",data)
    generations.mkdir(exist_ok=True)
    pointer=state/"duolite-generation.json"
    def verify(generation):
        if not isinstance(generation,str) or not player.SHA.fullmatch(generation):
            raise player.Refused("invalid PMJS generation identity")
        folder=checked_directory(generations/generation,data)
        receipt=folder/"receipt.json"
        if receipt.is_symlink() or not receipt.is_file():raise player.Refused("unowned PMJS generation")
        actual=player.load_json(receipt)
        if not isinstance(actual,dict) or set(actual)!=set(texts) or hashlib.sha256(json.dumps(actual,sort_keys=True).encode()).hexdigest()!=generation:
            raise player.Refused("invalid PMJS generation receipt")
        for name,digest in actual.items():
            p=folder/name
            if p.is_symlink() or not p.is_file() or player.sha(p)!=digest:
                raise player.Refused("user-modified or unowned PMJS config: "+name)
        return folder
    if pointer.is_symlink():raise player.Refused("unsafe PMJS generation pointer")
    if pointer.exists():
        current=player.load_json(pointer)
        if not isinstance(current,dict) or set(current)!={"generation"}:raise player.Refused("invalid PMJS generation pointer")
        verify(current["generation"])
    final=checked_directory(generations/identity,data)
    if not final.exists():
        # A crash before rename leaves only a private incomplete pending folder.
        # A crash after rename but before pointer publication leaves a complete,
        # independently verifiable generation. No old files or saves are changed.
        pending=Path(tempfile.mkdtemp(prefix=".pending-",dir=generations))
        for name,value in texts.items():player.atomic_text(pending/name,value)
        player.atomic_text(pending/"receipt.json",json.dumps(expected,sort_keys=True)+"\n")
        try:os.rename(pending,final)
        except OSError:
            if not final.exists():raise
    final=verify(identity)
    player.atomic_text(pointer,json.dumps({"generation":identity})+"\n")
    return cmd+["--config",str(final/"duolite-config.json"),"--patch",str(final/"duolite-profile.js")]
