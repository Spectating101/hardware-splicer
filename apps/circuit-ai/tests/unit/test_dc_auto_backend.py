import pytest

from src.engines import rust_dc
from src.engines.dc_mna import solve_dc_with_backend, SingularMatrixError
from src.engines.netlist import CircuitNetlist, Resistor, VoltageSource


def ladder(n):
    return CircuitNetlist(resistors=[Resistor(f"R{i}", f"N{i}", "0", 1000.0) for i in range(n)] +
                          [Resistor(f"T{i}", f"N{i}", f"N{i-1}", 10.0) for i in range(1,n)],
                          voltage_sources=[VoltageSource("V","N0","0",5.0)])


def test_auto_small_and_default_remain_python(monkeypatch):
    monkeypatch.delenv("CIRCUIT_AI_DC_BACKEND", raising=False)
    def no_native(*a, **kw):
        pytest.fail("native not expected")
    monkeypatch.setattr(rust_dc,"solve_dc_rust",no_native)
    assert solve_dc_with_backend(ladder(8),backend="auto")[1]=="python"
    assert solve_dc_with_backend(ladder(128))[1]=="python"


def test_auto_falls_back_only_for_library_unavailable(monkeypatch):
    def unavailable(*a, **kw):
        raise rust_dc.RustLibraryUnavailable("missing")
    monkeypatch.setattr(rust_dc,"solve_dc_rust",unavailable)
    assert solve_dc_with_backend(ladder(128),backend="auto")[1]=="python"
    with pytest.raises(rust_dc.RustLibraryUnavailable):
        solve_dc_with_backend(ladder(128),backend="rust_strict")
    def failed(*a, **kw):
        raise SingularMatrixError("failed")
    monkeypatch.setattr(rust_dc,"solve_dc_rust",failed)
    with pytest.raises(SingularMatrixError):
        solve_dc_with_backend(ladder(128),backend="auto")


def test_auto_large_uses_real_native_and_matches_python():
    net=ladder(128)
    try:
        rust,backend=solve_dc_with_backend(net,backend="rust_strict")
    except rust_dc.RustLibraryUnavailable:
        pytest.skip("native library not built")
    assert backend=="rust"
    assert solve_dc_with_backend(net,backend="auto")== (rust,"rust")
    py,_=solve_dc_with_backend(net,backend="python")
    assert rust.node_v==pytest.approx(py.node_v,rel=1e-8,abs=1e-9)
    assert rust.resistor_i==pytest.approx(py.resistor_i,rel=1e-8,abs=1e-9)


def test_native_binding_cached_by_resolved_path(tmp_path, monkeypatch):
    one, two = tmp_path / "one.so", tmp_path / "two.so"
    one.touch()
    two.touch()
    loads = []

    class Function:
        pass

    class Library:
        circuit_ai_solve_dc = Function()

    def load(path):
        loads.append(path)
        return Library()

    rust_dc._bind_library.cache_clear()
    monkeypatch.setattr(rust_dc, "_open_library", load)
    try:
        monkeypatch.setenv("CIRCUIT_AI_RUST_DC_LIB", str(one))
        first = rust_dc._load_lib()
        assert rust_dc._load_lib() is first
        monkeypatch.setenv("CIRCUIT_AI_RUST_DC_LIB", str(two))
        assert rust_dc._load_lib() is not first
        monkeypatch.setenv("CIRCUIT_AI_RUST_DC_LIB", str(one))
        assert rust_dc._load_lib() is first
        assert loads == [one, two]
        monkeypatch.setenv("CIRCUIT_AI_RUST_DC_LIB", str(tmp_path / "missing.so"))
        with pytest.raises(rust_dc.RustLibraryUnavailable):
            rust_dc._load_lib()
    finally:
        rust_dc._bind_library.cache_clear()
