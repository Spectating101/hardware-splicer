import json,math,random,statistics,time
from src.engines.netlist import CircuitNetlist,Resistor,VoltageSource,CurrentSource
from src.engines.dc_mna import _solve_dc_python,SingularMatrixError
from src.engines.rust_dc import solve_dc_rust
rng=random.Random(187)
rows=[]
for n in (8,32,128,256):
    nets=[]
    for k in range(12):
        resistors=[Resistor(f"R{i}",f"N{i}",f"N{i-1}",rng.uniform(10,1000)) for i in range(1,n)]
        resistors += [Resistor(f"L{i}",f"N{i}","0",rng.uniform(100,5000)) for i in range(n)]
        nets.append(CircuitNetlist(resistors=resistors,voltage_sources=[VoltageSource("V","N0","0",12.0)],current_sources=[CurrentSource("I",f"N{n-1}","0",.001)]))
    maxerr=0
    for net in nets:
        a,b=_solve_dc_python(net),solve_dc_rust(net)
        for key in ("node_v","vsource_i","resistor_i","resistor_p"):
            x,y=getattr(a,key),getattr(b,key)
            assert x.keys()==y.keys(),key
            for k in x:
                maxerr=max(maxerr,abs(x[k]-y[k]))
                assert math.isclose(x[k],y[k],rel_tol=1e-8,abs_tol=1e-9),(n,key,k,x[k],y[k])
    samples={}
    for label,fn in (("python",_solve_dc_python),("rust",solve_dc_rust)):
        t=[]
        for _ in range(5):
            start=time.perf_counter()
            for net in nets: fn(net)
            t.append((time.perf_counter()-start)*1000/len(nets))
        samples[label]=statistics.median(t)
    rows.append(dict(nodes=n,cases=len(nets),python_ms=samples["python"],rust_ms=samples["rust"],speedup=samples["python"]/samples["rust"],max_abs_error=maxerr))
bad=CircuitNetlist(resistors=[Resistor("R","A","B",100)],voltage_sources=[VoltageSource("V","C","0",5)])
for fn in (_solve_dc_python,solve_dc_rust):
    try: fn(bad)
    except SingularMatrixError: pass
    else: raise AssertionError("floating circuit accepted")
print(json.dumps({"dc":rows,"floating_circuit":"both rejected"},indent=2))
