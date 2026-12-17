"""Independent DC reference; declared resistor/current/source networks, not physical measurements."""
import json, math, random, subprocess, tempfile
from pathlib import Path
from src.engines.netlist import CircuitNetlist,Resistor,VoltageSource,CurrentSource
from src.engines.dc_mna import solve_dc_with_backend
rng=random.Random(812)
rows=[]
for n in (8,32,128,256):
    for case in range(3):
        rs=[Resistor(f"R{i}",f"n{i}",f"n{i-1}",rng.uniform(10,1000)) for i in range(1,n)]
        rs += [Resistor(f"L{i}",f"n{i}","0",rng.uniform(100,5000)) for i in range(n)]
        net=CircuitNetlist(resistors=rs,voltage_sources=[VoltageSource("Vsrc","n0","0",12.0)],current_sources=[CurrentSource("Isink",f"n{n-1}","0",.001)])
        sol,actual=solve_dc_with_backend(net,backend="auto")
        rust,_=solve_dc_with_backend(net,backend="rust_strict")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            lines=["independent DC parity"]+[f"R{x.name} {x.n1} {x.n2} {x.ohms:.17g}" for x in rs]+["Vsrc n0 0 12",f"Isink n{n-1} 0 .001",".control","set numdgt=15","set wr_singlescale","op","wrdata values.txt "+" ".join(f"v(n{i})" for i in range(n))+" i(vsrc)","quit",".endc",".end"]
            (p/"case.cir").write_text("\n".join(lines)+"\n")
            run=subprocess.run(["ngspice","-b","case.cir"],cwd=p,capture_output=True,text=True,timeout=15)
            assert run.returncode==0,run.stderr
            vals=list(map(float,(p/"values.txt").read_text().split()))
            assert len(vals)==n+2,(len(vals),n)
            ref=vals[1:]
        expected=[rust.node_v[f"n{i}"] for i in range(n)]+[rust.vsource_i["Vsrc"]]
        assert all(math.isclose(a,b,rel_tol=1e-7,abs_tol=1e-7) for a,b in zip(expected,ref)),(n,max(abs(a-b) for a,b in zip(expected,ref)))
        assert all(math.isclose(sol.node_v[k],v,rel_tol=1e-8,abs_tol=1e-9) for k,v in rust.node_v.items())
        rows.append(dict(nodes=n,case=case,auto_backend=actual,max_abs_error=max(abs(a-b) for a,b in zip(expected,ref))))
print(json.dumps({"reference":"ngspice DC operating point","tolerance":{"relative":1e-7,"absolute":1e-7},"cases":rows},indent=2))
