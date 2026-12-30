import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import sys
import tomllib

sys.path.insert(0,str(Path(__file__).resolve().parent))
import player as p

def put(root, rel, data):
    f=root/rel; f.parent.mkdir(parents=True,exist_ok=True)
    f.write_text(data,encoding="utf-8",newline="")
    return f

def web(root, engine="MV"):
    put(root,"index.html",'<html><head><title>Fixture</title></head><body><script src="js/'+("rpg_core.js" if engine=="MV" else "rmmz_core.js")+'"></script><script src="js/main.js"></script></body></html>')
    put(root,"data/System.json",'{"gameTitle":"Fixture","versionId":1}')
    put(root,"js/plugins.js",'// generated\nvar $plugins = [{"name":"Example","status":true},{"name":"Disabled","status":false}];')
    put(root,"js/plugins/Example.js",'const dep = require("fs");\r\nlet value=1;')
    put(root,"js/"+("rpg_core.js" if engine=="MV" else "rmmz_core.js"),"var sample = 7;")
    put(root,"js/main.js","var test = 1;")
    return root

class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_engines(self):
        for name,ext in p.ENGINE_FILES.items():
            root=self.root/name; put(root,"Game.ini","[Game]")
            put(root,"Data/Scripts."+ext,"scripts");put(root,"Data/System."+ext,"system")
            g=p.detect(root/"Game.ini")
            self.assertEqual(g.engine,name);self.assertTrue(g.native)
            self.assertEqual(len(g.fingerprints()),2)
        for engine,sub in (("MV","www"),("MZ",""),("MV","data/www")):
            root=self.root/("case"+str(len(list(self.root.iterdir())))); w=web(root/sub,engine)
            self.assertEqual(p.detect(root).engine,engine)
            self.assertEqual(p.detect(w/"index.html").webroot,w)
            self.assertEqual(p.detect(w/"index.html").root,root)
            self.assertEqual(p.game_id(p.detect(root),self.root),p.game_id(p.detect(w/"index.html"),self.root))
    def test_safe_detection(self):
        r=web(self.root/"one")
        put(r,"js/rmmz_core.js","")
        with self.assertRaises(p.Refused): p.detect(r)
        r=self.root/"missing";put(r,"Game.exe","not a game")
        with self.assertRaises(p.Refused): p.detect(r/"Game.exe")
        if os.name!="nt":
            r=web(self.root/"case")
            put(r,"js/Plugins.js","duplicate")
            with self.assertRaises(p.Refused): p.detect(r)
    def test_profile_exact_and_ambiguous(self):
        root=web(self.root/"one")
        g=p.detect(root); registry=self.root/"patches.json"
        rule={"id":"test","engine":"MV","file":"js/plugins/Example.js","find":"value=1","replace":"value=2","sha256_before":p.sha(root/"js/plugins/Example.js")}
        profile={"engine":"MV","enabled":True,"fingerprints":[g.fingerprints()],"patches":[rule],"duolite":{"fps":30}}
        registry.write_text(json.dumps({"schema":2,"enabled":True,"games":{"fixture":profile}}),encoding="utf8")
        key,row=p.select_profile(g,registry,None)
        self.assertEqual(key,"fixture");self.assertEqual(p.settings(row)["fps"],30)
        self.assertIn("value=2",p.patch_texts(g,row)["js/plugins/Example.js"])
        self.assertIn(b"value=1",(root/"js/plugins/Example.js").read_bytes())
        # A different copy sharing plugins but differing System cannot match.
        other=web(self.root/"other"); put(other,"data/System.json","{}")
        self.assertIsNone(p.select_profile(p.detect(other),registry,None)[0])
        registry.write_text(json.dumps({"schema":2,"enabled":True,"games":{"a":profile,"b":profile}}),encoding="utf8")
        with self.assertRaises(p.Refused): p.select_profile(g,registry,None)
    def test_patch_refusal(self):
        g=p.detect(web(self.root/"one"))
        base={"id":"test","engine":"MV","file":"js/plugins/Example.js","find":"value=1","replace":"value=2"}
        for changes in ({"file":"../outside.js"},{"sha256_before":"0"*64},{"find":"not there"},{"expected_matches":2}):
            with self.assertRaises(p.Refused):p.patch_texts(g,{"enabled":True,"patches":[base|changes]})
        self.assertEqual(p.patch_texts(g,{"enabled":False,"patches":[base]}),{})
        with self.assertRaises(p.Refused):p.settings({"enabled":True,"duolite":{"fps":999}})
        with self.assertRaises(p.Refused):p.settings({"enabled":True,"duolite":{"command":"sh"}})
    def test_plugin_scan(self):
        g=p.detect(web(self.root/"one"))
        report=p.read_plugins(g)
        self.assertEqual([x["name"] for x in report["plugins"]],["Example"])
        self.assertEqual(report["plugins"][0]["modules"],["fs"])
        put(g.webroot,"js/plugins/Example.js",'require("child_process");')
        self.assertTrue(p.read_plugins(g)["warnings"])
        put(g.webroot,"js/plugins.js",'throw new Error("must not execute");')
        self.assertTrue(p.read_plugins(g)["warnings"])
    def test_save_identity_and_conflict(self):
        root=web(self.root/"roms"/"game"/"www")
        g=p.detect(root)
        save=p.save_dir(g,self.root)
        self.assertTrue(save.is_relative_to(self.root/"saves"/"mvmz"))
        put(save,"file.rpgsave","first")
        self.assertEqual(p.save_dir(g,self.root),save)
        put(root,"save/old.rpgsave","second")
        with self.assertRaises(p.Refused):p.save_dir(g,self.root)
    def test_config_overlay(self):
        root=web(self.root/"one")
        g=p.detect(root); st=self.root/"scratch";st.mkdir()
        raw='[engine]\nname="rpgmaker-mv"\n[game]\nwidth=816\nheight=624\n[scripts]\nlibs=[]\nincludes=[]\nentry="js/main.js"\n'
        with patch("player.subprocess.run",return_value=subprocess.CompletedProcess([],0,raw,"")):
            config=p.make_config(g,Path("/quix"),st,self.root/"saves",p.settings({}),{"js/main.js":"patched"})
        data=tomllib.loads(config.read_text(encoding="utf8"))
        self.assertEqual(data["game"]["rom"],str(root))
        self.assertEqual(data["scripts"]["entry"],"js/main.js")
        self.assertEqual((st/"gamedata/js/main.js").read_text(),"patched")
        self.assertEqual((root/"js/main.js").read_text(),"var test = 1;")
    def test_managed_overlay_rollback(self):
        state=self.root/"st"; state.mkdir()
        p.install_overlay(state,{"js/test.js":"one"})
        p.install_overlay(state,{"js/test.js":"two"})
        self.assertEqual((state/"gamedata/js/test.js").read_text(),"two")
        p.install_overlay(state,{})
        self.assertFalse((state/"gamedata/js/test.js").exists())
        self.assertTrue(any((f/"js/test.js").is_file() for f in state.glob("overlay-*")))
        put(state,"gamedata/js/test.js","user data")
        with self.assertRaises(p.Refused):p.install_overlay(state,{"js/test.js":"three"})
        self.assertEqual((state/"gamedata/js/test.js").read_text(),"user data")
    def test_pmjs_prepare(self):
        from pmjs_adapter import prepare
        g=p.detect(web(self.root/"한글 게임"))
        rule={"id":"test","engine":"MV","file":"js/plugins/Example.js","find":"value=1","replace":"value=2"}
        cmd=prepare(g,self.root,Path("/native/bin/pmjs"),{"enabled":True,"patches":[rule]})
        adapter=Path(cmd[cmd.index("--patch")+1])
        self.assertIn('interceptLoad',adapter.read_text())
        self.assertIn("value=2",adapter.read_text())
        self.assertIn(b"value=1",(g.webroot/"js/plugins/Example.js").read_bytes())
        cmd2=prepare(g,self.root,Path("/native/bin/pmjs"),{"enabled":False})
        self.assertEqual(cmd[:cmd.index("--config")],cmd2[:cmd2.index("--config")])
        adapter=Path(cmd2[cmd2.index("--patch")+1])
        self.assertIn('var rows = []',adapter.read_text())
        original=adapter.read_text();adapter.write_text("user edit")
        with self.assertRaises(p.Refused):prepare(g,self.root,Path("/native/bin/pmjs"),{"enabled":False})
        adapter.write_text(original,encoding="utf8",newline="")
        rule["file"]="js/main.js";rule["find"]="test = 1"
        with self.assertRaises(p.Refused):prepare(g,self.root,Path("/native/bin/pmjs"),{"enabled":True,"patches":[rule]})
    def test_pmjs_interrupted_first_prepare(self):
        from pmjs_adapter import prepare
        g=p.detect(web(self.root/"first"))
        binary=Path("/native/bin/pmjs")
        original=p.atomic_text
        def interrupt(path,text):
            if path.name=="duolite-profile.js":raise OSError("simulated interruption during generation")
            original(path,text)
        with patch("player.atomic_text",side_effect=interrupt):
            with self.assertRaises(OSError):prepare(g,self.root,binary,{"enabled":False})
        cmd=prepare(g,self.root,binary,{"enabled":False})
        self.assertIn("var rows = []",Path(cmd[cmd.index("--patch")+1]).read_text())
    def test_pmjs_interrupted_generation(self):
        from pmjs_adapter import prepare
        g=p.detect(web(self.root/"fault"))
        binary=Path("/native/bin/pmjs")
        good=prepare(g,self.root,binary,{"enabled":False})
        state=Path(good[good.index("--state")+1])
        save=Path(good[good.index("--save-root")+1]);put(save,"save.dat","preserve")
        before=(state/"duolite-generation.json").read_bytes()
        profile={"enabled":True,"patches":[{"id":"a","engine":"MV","file":"js/plugins/Example.js","find":"value=1","replace":"value=2"}]}
        original=p.atomic_text
        def interrupt(path,text):
            if path.name=="duolite-generation.json":raise OSError("simulated interrupted publication")
            original(path,text)
        with patch("player.atomic_text",side_effect=interrupt):
            with self.assertRaises(OSError):prepare(g,self.root,binary,profile)
        self.assertEqual((state/"duolite-generation.json").read_bytes(),before)
        self.assertEqual((save/"save.dat").read_text(),"preserve")
        recovered=prepare(g,self.root,binary,profile)
        self.assertIn("value=2",Path(recovered[recovered.index("--patch")+1]).read_text())
        self.assertNotEqual((state/"duolite-generation.json").read_bytes(),before)
    def test_pmjs_save_directory_guard(self):
        from pmjs_adapter import prepare
        g=p.detect(web(self.root/"saveguard"))
        cmd=p.pmjs_plan(g,self.root,Path("/native/bin/pmjs"))
        save=Path(cmd[cmd.index("--save-root")+1])
        save.parent.mkdir(parents=True)
        outside=self.root/"other-data";outside.mkdir()
        save.symlink_to(outside,target_is_directory=True)
        with self.assertRaises(p.Refused):
            prepare(g,self.root,Path("/native/bin/pmjs"),{"enabled":False})
        self.assertEqual(list(outside.iterdir()),[])
    def test_pmjs_per_game_runtime(self):
        from pmjs_adapter import runtime_profile
        self.assertEqual(runtime_profile({})["PMJS_RENDER_HZ"],"60")
        self.assertEqual(runtime_profile({"enabled":True,"duolite":{"fps":30}})["PMJS_RENDER_HZ"],"30")
        self.assertEqual(runtime_profile({"enabled":True,"pmjs":{"window_size":"1280x720"}})["PMJS_WINDOW_SIZE"],"1280x720")
        with self.assertRaises(p.Refused):runtime_profile({"enabled":True,"pmjs":{"render_hz":0}})
        with self.assertRaises(p.Refused):runtime_profile({"enabled":True,"pmjs":{"logic_hz":30}})
    def test_owner_environment(self):
        from pmjs_owner import exact_environment
        env={"BANANA_DUO_MVMZ_SESSION":"duolite-mvmz-owner-v1","BANANA_SA_PAUSE_FILE":"/run/banana/rpg-pause-123",
            "BANANA_RA_CMD":"/run/banana/retroarch.cmd","BANANA_TOP":"DSI-1","BANANA_BOTTOM":"DP-1",
            "BANANA_TOP_ROTATION":"270","BANANA_TOUCH_TOP":"4a88000.i2c","BANANA_TOUCH":"4c80000.i2c",
            "SDL_VIDEODRIVER":"offscreen","SDL_BANANA_PANELS":"top","SDL_BANANA_TOP":"DSI-1","BANANA_DRM_LEASE_FD":"4"}
        self.assertEqual(exact_environment(env,123),4)
        self.assertEqual(exact_environment(env|{'BANANA_DUO_MVMZ_SESSION':'duolite-mvmz-owner-test-v1'},123),4)
        with self.assertRaises(p.Refused):exact_environment(env,124)
        with self.assertRaises(p.Refused):exact_environment(env|{"SDL_VIDEODRIVER":"kmsdrm"},123)
        with self.assertRaises(p.Refused):exact_environment(env|{"BANANA_DRM_LEASE_FD":"2"},123)
    def test_json_duplicate(self):
        f=put(self.root,"bad.json",'{"schema":2,"schema":1}')
        with self.assertRaises(p.Refused):p.load_json(f)

if __name__=="__main__":unittest.main()
