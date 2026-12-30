"""PMJS's supported pre-bootstrap plugin interceptor adapter.

Generated files contain only local, user-provided plugin source and are never
included in this repository or firmware distribution.
"""
import json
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
    config=state/"duolite-config.json"
    script=state/"duolite-profile.js"
    receipt=state/"duolite-managed.json"
    if receipt.is_symlink(): raise player.Refused("unsafe PMJS receipt")
    prior=player.load_json(receipt) if receipt.is_file() else {}
    if not isinstance(prior,dict): raise player.Refused("invalid PMJS receipt")
    for p in (config,script):
        if p.is_symlink(): raise player.Refused("unsafe generated profile path")
        if p.exists() and (not p.is_file() or prior.get(p.name)!=player.sha(p)):
            raise player.Refused("user-modified or unowned PMJS config: "+p.name)
    # Disable optional offline asset preparation only for the initial
    # qualification baseline. Benchmark its real cost/benefit later.
    player.atomic_text(config,json.dumps({"assetPreparation":{"enabled":False}},indent=2)+"\n")
    # Always pass an adapter even when empty: the PMJS CLI otherwise reuses
    # previously prepared adapters when no explicit --patch is supplied.
    player.atomic_text(script,adapter)
    player.atomic_text(receipt,json.dumps({p.name:player.sha(p) for p in (config,script)},indent=2)+"\n")
    return cmd+["--config",str(config),"--patch",str(script)]
