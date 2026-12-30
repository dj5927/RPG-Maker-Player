from pathlib import Path
import os,subprocess,tempfile,json
import player
from rgss_profile import for_project
repo=Path(__file__).resolve().parent.parent
loader=repo/'preload/common/rpgmp_rgss_patches.rb'
rubies=['/opt/rpgmp-host-ruby187/bin/ruby','/opt/rpgmp-host-ruby193/bin/ruby','/usr/bin/ruby']
with tempfile.TemporaryDirectory(prefix="rgss-compat-") as tmp:
    data=Path(tmp)
    for engine,ext in player.ENGINE_FILES.items():
        g=data/'roms'/engine; (g/'Data').mkdir(parents=True)
        (g/'Game.ini').write_text('[Game]')
        (g/'Data'/('Scripts.'+ext)).write_bytes(b'synthetic scripts archive')
        (g/'Data'/('System.'+ext)).write_bytes(engine.encode())
        game=player.detect(g)
        registry=data/'banana/rpgmaker/_compat/patches.json'
        registry.parent.mkdir(parents=True,exist_ok=True)
        profile={"engine":engine,"enabled":True,"fingerprints":[game.fingerprints()],"patches":[{"id":"fixture","engine":engine,"section":"Fixture","find":"value = 1","replace":"value = 2","expected_matches":1}]}
        for ruby in rubies:
            if not Path(ruby).is_file(): continue
            for mode in ("enabled","wrong-content","disabled"):
                if mode=="wrong-content":
                    fp=dict(game.fingerprints());fp["Data/System."+ext]="0"*64
                    row=profile|{"fingerprints":[fp]}
                elif mode=="disabled": row=profile|{"enabled":False}
                else: row=profile
                registry.write_text(json.dumps({"schema":2,"enabled":True,"games":{"fixture":row}}))
                env=os.environ|for_project(game,data)
                expected='value = 2' if mode=='enabled' else 'value = 1'
                code="$RGSS_SCRIPTS=[[1,'Fixture',nil,'value = 1']]; load ARGV[0]; abort 'bad result' unless $RGSS_SCRIPTS[0][3]==ARGV[1]; puts 'PASS '+RUBY_VERSION"
                cmd=[ruby,'-e',code,str(loader),expected]
                result=subprocess.run(cmd,env=env,text=True,capture_output=True,check=True,timeout=20)
                assert "PASS " in result.stdout
                print(engine,mode,result.stdout.splitlines()[-1])
        assert (g/'Data'/('Scripts.'+ext)).read_bytes()==b'synthetic scripts archive'
