#!/usr/bin/env python3
"""Duo Lite RPG Maker candidate: read-only detection, profile matching and runtime routing.

This does not install firmware, alter the original game or start an unleased display.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import shutil
import sys
import tempfile
import tomllib
from dataclasses import dataclass

HERE = Path(__file__).resolve().parent
MAX_META = 4 * 1024 * 1024
MAX_SCRIPT = 12 * 1024 * 1024
SHA = re.compile(r"^[0-9a-fA-F]{64}$")
ENGINE_FILES = {"XP":"rxdata", "VX":"rvdata", "VXACE":"rvdata2"}
ARCHIVES = {"XP":".rgssad", "VX":".rgss2a", "VXACE":".rgss3a"}
MARKERS = {".rxproj":"XP", ".rvproj":"VX", ".rvproj2":"VXACE"}
NATIVE_MODULES = re.compile(rb"require\s*\(\s*['\"]([^'\"]{1,120})['\"]\s*\)")
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,70}$")

class Refused(ValueError): pass

def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out: raise Refused("duplicate JSON key: " + key)
        out[key] = value
    return out

def bounded(path, maximum=MAX_META):
    with path.open("rb") as f:
        raw = f.read(maximum + 1)
    if len(raw) > maximum: raise Refused("file too large: " + path.name)
    return raw

def load_json(path, limit=MAX_META):
    return json.loads(bounded(path, limit).decode("utf-8-sig"), object_pairs_hook=unique)

def rel_parts(value):
    if not isinstance(value, str) or len(value) > 250 or "\\" in value or ":" in value or "\x00" in value:
        raise Refused("invalid relative path")
    parts = value.split("/")
    if any(p in ("", ".", "..") for p in parts): raise Refused("unsafe relative path")
    return parts

def locate(root, value, required=False):
    """Exact/casefold lookup with collision and containment checks, no directory guessing."""
    base = root.resolve()
    path = base
    parts = rel_parts(value)
    for part in parts:
        if not path.is_dir():
            if required: raise Refused("missing " + value)
            return None
        found = [p for p in path.iterdir() if p.name.casefold() == part.casefold()]
        if len(found) > 1: raise Refused("case collision: " + value)
        if not found:
            if required: raise Refused("missing " + value)
            return None
        path = found[0]
        if path.is_symlink() or not path.resolve().is_relative_to(base):
            raise Refused("unsafe link: " + value)
    return path

def file_at(root, value):
    p = locate(root, value)
    return p if p is not None and p.is_file() else None

def sha(path):
    # No unbounded hash of unexpected giant files.
    return hashlib.sha256(bounded(path, 32*1024*1024)).hexdigest()

@dataclass(frozen=True)
class Game:
    engine: str
    root: Path
    entry: Path
    webroot: Path | None

    @property
    def native(self): return self.engine in ENGINE_FILES

    def fingerprints(self):
        root = self.webroot or self.root
        names = (["data/System.json", "js/plugins.js"] if not self.native else
                 ["Data/Scripts."+ENGINE_FILES[self.engine], "Data/System."+ENGINE_FILES[self.engine]])
        result = {}
        for name in names:
            p = file_at(root, name)
            if not p: return {}
            result[name] = sha(p)
        return result

def detect(entry):
    entry = Path(entry)
    if entry.is_symlink(): raise Refused("unsafe project entry")
    entry=entry.resolve(strict=True)
    base = entry if entry.is_dir() else entry.parent
    # A library entry may point directly to the nested web index. Keep the
    # original wrapper for its user-provided per-game compatibility manifest.
    project_base=base
    if entry.name.casefold()=="index.html" and base.name.casefold()=="www":
        project_base=base.parent.parent if base.parent.name.casefold()=="data" else base.parent
    # An explicit index.html selects that webroot; a launcher-selected Game.ini
    # or RPG Maker project file selects its parent, never an arbitrary executable.
    webroots = [base]
    if entry.is_dir() or entry.name.casefold() not in ("index.html",):
        for name in ("www", "data/www"):
            candidate = locate(base, name)
            if candidate and candidate.is_dir(): webroots.append(candidate)
    hits = []
    for root in dict.fromkeys(webroots):
        index = file_at(root, "index.html")
        if not index or not file_at(root, "data/System.json") or not file_at(root, "js/plugins.js"): continue
        for engine, marker in (("MV","js/rpg_core.js"),("MZ","js/rmmz_core.js")):
            if file_at(root,marker): hits.append(Game(engine,project_base,index,root))
    ini = file_at(base,"Game.ini")
    cfg = file_at(base,"mkxp.json")
    project = [p for p in base.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.casefold() in MARKERS]
    anchor = ini or cfg or (project[0] if len(project)==1 else None)
    if anchor:
        for engine, ext in ENGINE_FILES.items():
            if file_at(base,"Data/Scripts."+ext) or any(p.is_file() and not p.is_symlink() and p.suffix.casefold()==ARCHIVES[engine] for p in base.iterdir()) or any(MARKERS[p.suffix.casefold()]==engine for p in project):
                if entry.name.casefold() != "index.html":
                    hits.append(Game(engine,base,anchor,None))
    if len(hits)!=1:
        raise Refused("ambiguous game engine" if hits else "supported RPG Maker project not detected")
    return hits[0]

def game_id(game, data):
    # Path-stable ID, independent of edited game contents. Relative to media
    # root when possible, so changing a host mount prefix does not lose saves.
    anchor=game.webroot or game.root
    try: name=anchor.relative_to(data.resolve()).as_posix()
    except ValueError: name=anchor.as_posix()
    return hashlib.sha256((game.engine+":"+name).encode("utf-8")).hexdigest()[:32]

def read_plugins(game):
    if game.native: return {"plugins":[],"warnings":[]}
    root=game.webroot
    raw=bounded(file_at(root,"js/plugins.js")).decode("utf-8-sig")
    # RPG Maker's generated plugins.js is a JSON array preceded by a JS
    # declaration. Do not execute it, and do not mistake a comment for code.
    raw=re.sub(r"\A(?:\s|//[^\n]*\n|/\*.*?\*/)*", "", raw, flags=re.S)
    match=re.match(r"(?:var|let|const)\s+\$plugins\s*=\s*",raw)
    if not match: return {"plugins":[],"warnings":["plugins.js is custom JavaScript; manual scan needed"]}
    try:
        rows,end=json.JSONDecoder(object_pairs_hook=unique).raw_decode(raw,match.end())
        if not isinstance(rows,list) or len(rows)>1000: raise Refused("plugin list invalid")
    except (ValueError, TypeError): return {"plugins":[],"warnings":["plugins.js is not standard JSON"]}
    result=[]; warnings=[]
    for row in rows:
        if not isinstance(row,dict) or row.get("status") is not True: continue
        name=row.get("name")
        if not isinstance(name,str) or not name or len(name)>200 or "/" in name or "\\" in name or ":" in name or name in (".",".."):
            warnings.append("invalid plugin name"); continue
        p=file_at(root,"js/plugins/"+name+".js")
        if not p: warnings.append(name+": missing plugin file"); continue
        src=bounded(p,MAX_SCRIPT)
        mods=sorted({m.decode("utf-8","replace") for m in NATIVE_MODULES.findall(src)})
        if re.search(rb"(?i)\.dll\b|\.node\b|Win32API|child_process|greenworks",src):
            warnings.append(name+": native/desktop API references need compatibility testing")
        result.append({"name":name,"sha256":hashlib.sha256(src).hexdigest(),"modules":mods})
    return {"plugins":result,"warnings":warnings}

def select_profile(game, registry, manifest):
    # Central selection follows existing schema 2 in both public player builds.
    if registry and registry.is_file():
        root=load_json(registry)
        if not isinstance(root,dict) or root.get("schema")!=2: raise Refused("central schema 2 required")
        if root.get("enabled") is True:
            profiles=root.get("games")
            if not isinstance(profiles,dict) or len(profiles)>1000: raise Refused("invalid central profiles")
            base=game.webroot or game.root
            minimal=game.fingerprints()
            matches=[]
            for key, row in profiles.items():
                if not isinstance(row,dict) or row.get("engine")!=game.engine: continue
                variants=row.get("fingerprints")
                if not isinstance(variants,list) or len(variants)>32: continue
                for fp in variants:
                    if not isinstance(fp,dict) or not minimal or not set(minimal)<=set(fp) or len(fp)>8: continue
                    if any(not isinstance(v,str) or not SHA.fullmatch(v) for v in fp.values()): continue
                    checks=[]
                    for rel, expected in fp.items():
                        rel_parts(rel)
                        if not (rel in minimal or rel.startswith(("js/","data/","Data/")) and rel.endswith((".js",".json",".rxdata",".rvdata",".rvdata2"))):
                            checks.append(False); continue
                        p=file_at(base,rel)
                        checks.append(bool(p and (minimal.get(rel) or sha(p))==expected.lower()))
                    if all(checks):
                        matches.append((key,row)); break
            if len(matches)>1: raise Refused("ambiguous profile; no changes")
            if matches: return matches[0]
    if manifest and manifest.is_file():
        row=load_json(manifest,256*1024)
        if not isinstance(row,dict) or row.get("schema")!=1: raise Refused("local schema 1 required")
        return "local",row
    return None,{}

def settings(profile):
    # Only declarative, type-checked runtime choices; no commands or arbitrary flags.
    opts=profile.get("duolite",{}) if profile.get("enabled") is True else {}
    if not isinstance(opts,dict): raise Refused("invalid duolite profile settings")
    allowed={"fps","texture_budget","js_memory","webgl"}
    if set(opts)-allowed: raise Refused("unknown duolite profile setting")
    defaults={"fps":60,"texture_budget":128,"js_memory":256,"webgl":True}
    for k,v in opts.items():
        if k=="webgl":
            if type(v) is not bool: raise Refused("invalid webgl")
        elif type(v) is not int or (k=="fps" and v not in (30,60)) or (k!="fps" and not 32<=v<=512):
            raise Refused("invalid "+k)
        defaults[k]=v
    return defaults

def patch_texts(game, profile):
    if game.native or profile.get("enabled") is not True: return {}
    rules=profile.get("patches",[])
    if not isinstance(rules,list) or len(rules)>100: raise Refused("invalid patch list")
    originals={}; patched={}; seen=set()
    for rule in rules:
        if not isinstance(rule,dict): raise Refused("invalid patch object")
        if "enabled" in rule and type(rule["enabled"]) is not bool: raise Refused("invalid enabled flag")
        if rule.get("enabled",True) is False: continue
        if rule.get("engine") not in ("MV","MZ"): raise Refused("invalid script patch engine")
        if rule.get("engine") != game.engine: continue
        key=rule.get("id"); rel=rule.get("file"); before=rule.get("find"); after=rule.get("replace")
        if not isinstance(key,str) or not SAFE_ID.fullmatch(key) or key in seen: raise Refused("invalid or duplicate patch ID")
        seen.add(key); rel_parts(rel)
        if rel=="index.html": raise Refused("HTML patch requires separate script-order validation")
        if not (rel.startswith("js/") and rel.endswith(".js")): raise Refused("unsafe patch file")
        if not isinstance(before,str) or not before or len(before)>8192 or not isinstance(after,str) or len(after)>32768 or type(rule.get("expected_matches",1)) is not int or rule.get("expected_matches",1)!=1: raise Refused("invalid patch text")
        path=file_at(game.webroot,rel)
        if not path: raise Refused("patch file missing: "+rel)
        actual=path.relative_to(game.webroot).as_posix()
        if actual not in originals:
            raw=bounded(path,MAX_SCRIPT)
            originals[actual]=(hashlib.sha256(raw).hexdigest(),raw.decode("utf-8"))
            patched[actual]=originals[actual][1]
        expected=rule.get("sha256_before")
        if expected is not None and (not isinstance(expected,str) or not SHA.fullmatch(expected) or expected.lower()!=originals[actual][0]):
            raise Refused("patch hash mismatch: "+key)
        if patched[actual].count(before)!=1: raise Refused("patch match count mismatch: "+key)
        patched[actual]=patched[actual].replace(before,after,1)
    return {rel:text for rel,text in patched.items() if text!=originals[rel][1]}

def toml_value(v):
    if type(v) is bool: return str(v).lower()
    if type(v) is int: return str(v)
    if isinstance(v,str): return json.dumps(v,ensure_ascii=False)
    if isinstance(v,list): return "["+", ".join(toml_value(x) for x in v)+"]"
    if isinstance(v,dict): return "{ "+", ".join(toml_value(k)+" = "+toml_value(x) for k,x in v.items())+" }"
    raise Refused("unsupported generated TOML value")

def write_toml(path, document):
    lines=[]
    for section, fields in document.items():
        if not isinstance(fields,dict) or section not in ("engine","game","scripts","fonts","html","saves","controls"): continue
        lines.append("["+section+"]")
        for key,value in fields.items(): lines.append(toml_value(key)+" = "+toml_value(value))
        lines.append("")
    path.write_text("\n".join(lines),encoding="utf-8")

def save_dir(game,data):
    # Quix's sandbox requires the save directory inside the port directory.
    # Keep one stable per-game port root on the data card, rather than
    # weakening the sandbox or moving existing user saves automatically.
    state=data/"saves"/"mvmz"/game_id(game,data)
    central=state/"gamedata"/"save"
    for path in (data/"saves",data/"saves"/"mvmz",state,state/"gamedata",central):
        if path.is_symlink(): raise Refused("unsafe save path")
    legacy=locate(game.webroot,"save")
    if legacy and not legacy.is_dir(): raise Refused("game save is not a directory")
    # Preserve existing loose saves and avoid a silent new-game illusion.
    # A later import UI can explicitly copy/verify them into this port.
    if legacy and any(legacy.iterdir()):
        raise Refused("existing game save: explicit verified import required")
    central.mkdir(parents=True,exist_ok=True)
    return central.resolve()

def atomic_text(path, text):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",encoding="utf-8",newline="",dir=path.parent,delete=False) as f:
        f.write(text); f.flush(); os.fsync(f.fileno()); temporary=Path(f.name)
    os.replace(temporary,path)

def install_overlay(state, changes):
    """Private per-game overlay; refuse unowned files and preserve old revisions."""
    receipt=state/"managed-patches.json"
    if receipt.is_symlink(): raise Refused("unsafe patch receipt")
    old=load_json(receipt) if receipt.is_file() else {}
    if not isinstance(old,dict): raise Refused("invalid patch receipt")
    desired={rel:hashlib.sha256(text.encode("utf-8")).hexdigest() for rel,text in changes.items()}
    for rel,digest in old.items():
        parts=rel_parts(rel)
        if not rel.startswith("js/") or not rel.endswith(".js") or not isinstance(digest,str) or not SHA.fullmatch(digest): raise Refused("invalid managed patch")
        f=state/"gamedata"/Path(*parts)
        if f.is_symlink() or not f.is_file() or sha(f)!=digest: raise Refused("managed overlay changed: "+rel)
    for rel in desired:
        f=state/"gamedata"/Path(*rel_parts(rel))
        if f.is_symlink() or any(parent.is_symlink() for parent in f.parents if parent.is_relative_to(state)):
            raise Refused("unsafe overlay path")
        if f.exists() and rel not in old: raise Refused("unowned overlay exists: "+rel)
    # No deletion. Previously generated bytes are kept in an isolated
    # revision folder, never alongside the runtime's active gamedata.
    if old==desired: return
    backup=Path(tempfile.mkdtemp(prefix="overlay-",dir=state))
    for rel,digest in old.items():
        if desired.get(rel)==digest: continue
        src=state/"gamedata"/Path(*rel_parts(rel)); dest=backup/Path(*rel_parts(rel))
        dest.parent.mkdir(parents=True,exist_ok=True); os.replace(src,dest)
    for rel,text in changes.items():
        if old.get(rel)==desired[rel]: continue
        atomic_text(state/"gamedata"/Path(*rel_parts(rel)),text)
    atomic_text(receipt,json.dumps(desired,indent=2)+"\n")

def make_config(game, quix, state, save, options, changes, rom=None):
    # Generate script order and HTML ids using the pinned runtime. No game
    # execution occurs in --gen-config. Files patched in the view are private.
    proc=subprocess.run([str(quix),"--gen-config",str(game.webroot)],capture_output=True,text=True,encoding="utf-8",errors="strict",timeout=30,check=True,env=runtime_env(quix))
    original=tomllib.loads(proc.stdout)
    if not isinstance(original.get("scripts"),dict): raise Refused("runtime did not generate script list")
    document={k:v for k,v in original.items() if k in ("engine","game","scripts","fonts","html","saves","controls")}
    document.setdefault("engine",{}).update(options)
    game_config=document.setdefault("game",{})
    game_config["rom"]=str(rom if rom is not None else game.webroot.resolve())
    game_config["game_dir"]=""
    game_config["id"]=state.name
    # No stock mod/achievement or arbitrary hook is imported implicitly.
    game_config.pop("mods",None)
    document.setdefault("controls",{})["gamepad"]=True
    document["saves"]={"dir":"save","files":["*.rpgsave" if game.engine=="MV" else "*.rmmzsave"],"local_storage":"localstorage.json"}
    install_overlay(state,changes)
    config=state/"game.toml"
    write_toml(config,document)
    return config

def runtime_env(quix):
    env=os.environ.copy()
    libs=quix.parent/"libs"
    # Firmware-adapted SDL and Mesa must take precedence: the upstream
    # release only includes auxiliary libraries in libs, not SDL itself.
    if libs.is_dir(): env["LD_LIBRARY_PATH"]=str(libs)+(":"+env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    return env

def inspect(game, data, registry, manifest):
    pid, prof=select_profile(game,registry,manifest)
    report={"engine":game.engine,"root":str(game.root),"entry":str(game.entry),"webroot":str(game.webroot) if game.webroot else None,
            "game_id":game_id(game,data),"fingerprints":game.fingerprints(),"profile":pid,
            "profile_enabled":prof.get("enabled") is True}
    report.update(read_plugins(game))
    if not game.native: report.update({"settings":settings(prof),"changed_files":sorted(patch_texts(game,prof))})
    return report

def launch_qa(game, data, quix, registry, manifest, frames):
    if game.native: raise Refused("RGSS uses the existing firmware launcher, not quixjs")
    _,prof=select_profile(game,registry,manifest)
    changes=patch_texts(game,prof)
    if not (game.webroot/".rpgmp-qa-fixture").is_file():
        raise Refused("qa-dummy accepts only marked synthetic test projects")
    save=save_dir(game,data)
    state=save.parents[1]
    # The runtime sandbox requires the ROM inside the port. Only copy a
    # deliberately marked synthetic fixture in this QA command. No real game
    # is copied or re-homed without an explicit migration workflow.
    rom=state/"rom"
    if not rom.exists():
        shutil.copytree(game.webroot,rom)
    if detect(rom).fingerprints()!=game.fingerprints():
        raise Refused("QA fixture changed; use a new scratch directory")
    config=make_config(game,quix,state,save,settings(prof),changes,rom="rom")
    args=[str(quix),"-b","dummy","--fixed-step","--frames",str(frames),"-c",str(config)]
    return subprocess.run(args,env=runtime_env(quix),cwd=state,timeout=90).returncode

def pmjs_plan(game,data,pmjs):
    if game.native: raise Refused("RGSS uses the existing MKXP runtime")
    identity=game_id(game,data)
    save=data/"saves"/"mvmz"/identity/"pmjs-save"
    state=data/"banana"/"rpgmaker"/"pmjs"/identity
    return [str(pmjs),"run","--game",str(game.webroot),"--state",str(state),
            "--save-root",str(save),"--asset-cache-root",str(state/"asset-cache")]

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("inspect","qa-dummy","rgss-route","pmjs-plan","pmjs-prepare","pmjs-run-owner"))
    ap.add_argument("entry",type=Path)
    ap.add_argument("--data",type=Path,required=True)
    ap.add_argument("--registry",type=Path)
    ap.add_argument("--quix",type=Path)
    ap.add_argument("--pmjs",type=Path)
    ap.add_argument("--frames",type=int,default=120)
    args=ap.parse_args(argv)
    try:
        game=detect(args.entry)
        data=args.data.resolve()
        registry=args.registry or data/"banana"/"rpgmaker"/"_compat"/"patches.json"
        manifest=file_at(game.webroot or game.root,"rpgmp-patches.json")
        if manifest is None and not game.native and game.root!=game.webroot:
            manifest=file_at(game.root,"rpgmp-patches.json")
        if args.mode=="inspect":
            print(json.dumps(inspect(game,data,registry,manifest),ensure_ascii=False,indent=2));return 0
        if args.mode in ("pmjs-plan","pmjs-prepare","pmjs-run-owner"):
            binary=args.pmjs or Path("/usr/lib/banana/rpg/pmjs/bin/pmjs")
            if args.mode in ("pmjs-prepare","pmjs-run-owner"):
                if args.mode=="pmjs-run-owner":
                    from pmjs_owner import require_owner
                    require_owner(game,data,binary)
                from pmjs_adapter import prepare
                _,profile=select_profile(game,registry,manifest)
                command=prepare(game,data,binary,profile)
            else:
                command=pmjs_plan(game,data,binary)
            if args.mode=="pmjs-run-owner":
                # Shader/cache writes belong to the private game state rather
                # than the read-only root. Refuse links in the generated cache.
                from pmjs_adapter import checked_directory, runtime_profile
                cache=checked_directory(Path(command[command.index("--state")+1])/"shader-cache",data)
                cache.mkdir(parents=True,exist_ok=True)
                os.environ.update(runtime_profile(profile))
                os.environ["MESA_SHADER_CACHE_DIR"]=str(cache)
                os.environ["XDG_CACHE_HOME"]=str(cache)
                # exec keeps the exact same PID used by the parent's marker.
                os.execv(str(binary),command)
            print(json.dumps(command,ensure_ascii=False));return 0
        if args.mode=="rgss-route":
            if not game.native: raise Refused("MV/MZ require native JS runtime")
            # For the existing launcher integration: report the real command;
            # no live hardware access or new display-owning path is created.
            print(json.dumps(["/usr/libexec/banana/run-rpg","mkxp",str(game.entry)],ensure_ascii=False));return 0
        if not args.quix or not args.quix.is_file() or not 1<=args.frames<=600: raise Refused("validated runtime and 1..600 frames required")
        return launch_qa(game,data,args.quix.resolve(),registry,manifest,args.frames)
    except (Refused,OSError,ValueError,subprocess.SubprocessError) as ex:
        print("rpg-maker-player: "+str(ex),file=sys.stderr);return 2

if __name__=="__main__": sys.exit(main())
