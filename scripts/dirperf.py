#!/usr/bin/env python3
"""Extended matched directory workloads (native-created synthetic volume)."""
import pathlib,tempfile,statistics,collections
import run as vm
def main():
    if vm.os.geteuid()==0:raise RuntimeError("Do not run host script as root")
    vm.os.chdir(vm.ROOT)
    for p in (vm.IMAGES,vm.TMP):
        if p.is_symlink():raise RuntimeError("Refusing symlink directory")
        p.mkdir(exist_ok=True)
    vm.simple();vm.complex_images();vm.run("make","-j2")
    original=vm.IMAGES/"complex.img";before=vm.sha(original)
    seed=vm.IMAGES/"dirperf.img"
    if not seed.exists():
        with tempfile.TemporaryDirectory(prefix="prepare-dirperf-",dir=vm.TMP) as path:
            d=pathlib.Path(path);new=vm.clone(original,d/"new.img");log=d/"prepare.log"
            vm.qemu(vm.initramfs("prepare-dirperf",d),[new],log,writable=True)
            assert "DIRPERF_PREP=PASS" in log.read_text()
            vm.os.link(new,seed);new.unlink()
    sha=vm.sha(seed)
    with tempfile.TemporaryDirectory(prefix="dirperf-",dir=vm.TMP) as path:
        d=pathlib.Path(path);a=vm.clone(seed,d/"a.img");b=vm.clone(seed,d/"b.img");log=d/"guest.log"
        vm.qemu(vm.initramfs("dirperf",d),[a,b],log)
        output=log.read_text();assert "DIRPERF_GUEST=PASS" in output
        samples=collections.defaultdict(dict);sums=collections.defaultdict(set)
        for l in output.splitlines():
            if l.startswith("DIRBENCH "):
                tok=dict(x.split("=",1) for x in l.split()[1:])
                key=(tok["workload"],tok["cache"],tok["driver"])
                rep=int(tok["rep"]);assert rep not in samples[key]
                samples[key][rep]=float(tok["ms"]);sums[tok["workload"]].add((tok["units"],tok["sum"]))
        assert len(samples)==16 and all(set(t)=={0,1,2} for t in samples.values())
        assert len(sums)==4 and all(len(s)==1 for s in sums.values())
        for key,v in sorted(samples.items()):print(*key,statistics.median(v.values()),"samples",v)
        assert vm.sha(a)==sha and vm.sha(b)==sha
        vm.persist(log,"dirperf")
    assert vm.sha(seed)==sha and vm.sha(original)==before
    print("DIRPERF_SUITE=PASS: all synthetic images unchanged.")
if __name__=="__main__":main()
