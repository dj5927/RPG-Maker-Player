from pathlib import Path
import os,subprocess,tarfile,tempfile,hashlib,sys
repo=Path(__file__).resolve().parent.parent
qa=repo/'.duolite-qa'
pins={'quixjs-0.7.0-linux-aarch64.tar.gz':'724014d98f48cc6a8644298122eefc57e5c830188b7188f7b72dfed94157c138',
      'pmjs-linux-arm64-5569021.tar.gz':'0395b4d926740196659fcf3f84788dde4ef8cbd13843afc89ec8c8677a280a46'}
def call(cmd,timeout=60,check=True):
    print('RUN',str(cmd[0]),' '.join(str(v) for v in cmd[1:]),flush=True)
    r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=timeout)
    print(r.stdout,flush=True)
    if check and r.returncode: raise RuntimeError(str(r.returncode))
    return r
with tempfile.TemporaryDirectory(prefix='rpgmp-arm64-') as temp:
    root=Path(temp)
    for name,digest in pins.items():
        p=qa/name; assert hashlib.sha256(p.read_bytes()).hexdigest()==digest
        with tarfile.open(p) as archive: archive.extractall(root,filter='data')
    quix=root/'quixjs-0.7.0-linux-aarch64'
    pm=root/'pmjs-linux-arm64'
    call(['file',str(quix/'quixjs'),str(pm/'bin/node')])
    for exe in (quix/'quixjs',pm/'bin/node',pm/'lib/pmjs_native.node'):
        out=subprocess.check_output(['readelf','--version-info',str(exe)],text=True)
        import re
        versions=sorted(set(re.findall(r'GLIBC_(\d+\.\d+)',out)),key=lambda x:tuple(map(int,x.split('.'))))
        print(exe.name,'max glibc',versions[-1] if versions else '-')
    command=['qemu-aarch64','-L','/usr/aarch64-linux-gnu','-E','LD_LIBRARY_PATH='+str(quix/'libs')+':/usr/lib/aarch64-linux-gnu',str(quix/'quixjs')]
    call(command+['--version'])
    node=['qemu-aarch64','-L','/usr/aarch64-linux-gnu','-E','LD_LIBRARY_PATH='+str(pm/'lib')+':/usr/lib/aarch64-linux-gnu',str(pm/'bin/node')]
    call(node+['--version'])
    call(node+[str(pm/'share/pmjs/tools/package-self-test.cjs'),str(pm)],timeout=120)
    call(node+[str(repo/'duolite/test-parent-fd.cjs')],timeout=60)
    call(['patch','--dry-run','-p1','-d',str(pm/'share/pmjs'),'-i',str(repo/'duolite/pmjs-supervisor-lease.patch')])
    print('PMJS runner header:',(pm/'bin/pmjs').read_text().splitlines()[:15])
    # Write a local shell adapter for QEMU only on the Linux test host.
    wrapper=root/'quix-qemu'
    import shlex
    wrapper.write_text('#!/bin/sh\nexec '+shlex.join(command)+' "$@"\n')
    wrapper.chmod(0o755)
    sys.path.insert(0,str(repo/'duolite'))
    import player as p
    from test_player import web,put
    from pmjs_adapter import prepare
    for engine in ('MV','MZ'):
        data=root/engine; game=web(data/'roms'/'fixture',engine)
        # Synthetic engine scripts only. Explicitly check the overlay actually
        # changed execution, and write a standard localStorage record.
        put(game,'.rpgmp-qa-fixture','synthetic')
        put(game,'js/main.js','console.log("OLD_FIXTURE"); console.log("BEFORE:"+localStorage.getItem("qa")); localStorage.setItem("qa","fixture"); setTimeout(function(){ var saved=JSON.parse(quix.storage.read()||"{}"); quix.exit(saved.qa==="fixture"?0:4); },350);')
        put(game,'rpgmp-patches.json',__import__('json').dumps({'schema':1,'enabled':True,'patches':[{'id':'smoke','engine':engine,'file':'js/main.js','find':'OLD_FIXTURE','replace':'PATCHED_'+engine}]}))
        r=call([sys.executable,str(repo/'duolite/player.py'),'qa-dummy',str(game),'--data',str(data),'--quix',str(wrapper),'--frames','60'],timeout=120)
        assert 'PATCHED_'+engine in r.stdout and 'OLD_FIXTURE' not in r.stdout
        assert 'OLD_FIXTURE' in (game/'js/main.js').read_text()
        save=p.save_dir(p.detect(game),data)
        print('SAVE CONTENTS',list(x.name for x in save.iterdir()))
        assert (save/'localstorage.json').is_file(), 'missing localStorage'
        # Disable patch and repeat; persisted storage must be visible and no stale script may win.
        put(game,'rpgmp-patches.json','{"schema":1,"enabled":false}')
        r2=call([sys.executable,str(repo/'duolite/player.py'),'qa-dummy',str(game),'--data',str(data),'--quix',str(wrapper),'--frames','60'],timeout=120)
        assert 'OLD_FIXTURE' in r2.stdout and 'PATCHED_'+engine not in r2.stdout and 'BEFORE:fixture' in r2.stdout
        assert (save/'localstorage.json').is_file()
        print('REAL ARM64',engine,'PASS')

        profile={"enabled":True,"patches":[{"id":"native-plugin","engine":engine,"file":"js/plugins/Example.js","find":"value=1","replace":"value=2"}]}
        cmd=prepare(p.detect(game),data,pm/"bin/pmjs",profile)
        adapter=Path(cmd[cmd.index("--patch")+1])
        old=(game/"js/plugins/Example.js").read_bytes().decode("utf-8")
        test=root/"intercept-test.js"
        test.write_text("""
const vm=require('node:vm'), fs=require('node:fs'), assert=require('node:assert/strict');
const engine=process.argv[2], plugins=process.argv[3], adapter=process.argv[4], original=fs.readFileSync(process.argv[5],'utf8');
function setup() {
 const ctx=vm.createContext({PMJS:{},console,PMJS_RUNTIME_ENGINE:engine});
 vm.runInContext(fs.readFileSync(plugins,'utf8'),ctx);
 vm.runInContext(fs.readFileSync(adapter,'utf8'),ctx);
 return ctx.PMJS.plugins;
}
const p=setup();
function transform(name,path,source) { return p.loadScript(name,path,fn=>fn?fn(source):source); }
assert.equal(transform('Example.js','js/plugins/Example.js',original),original.replace('value=1','value=2'));
assert.equal(transform('Unrelated.js','js/plugins/Unrelated.js',original),original);
assert.throws(()=>transform('Example.js','js/plugins/Example.js',original+'changed'),/plugin changed/);
console.log('PMJS REAL ARM64 '+engine+' interceptor PASS');
""",encoding="utf-8")
        call(node+[str(test),engine.lower(),str(pm/"share/pmjs/js/pmjs-rpgmaker/plugins.js"),str(adapter),str(game/"js/plugins/Example.js")],timeout=60)
        assert (game/"js/plugins/Example.js").read_bytes().decode("utf8")==old
        cmd=prepare(p.detect(game),data,pm/"bin/pmjs",{"enabled":False})
        assert 'var rows = []' in Path(cmd[cmd.index("--patch")+1]).read_text()
