from pathlib import Path

from hardware_splicer import web_designer as wd

REPLY = """Here it is.

FILE: design/firmware/a/a.ino
```cpp
#include &lt;HID.h&gt;
void loop() { if (a &lt; b) {} }
```
END FILE

FILE: design/assembly.md
```
# Steps
```
wire it
```
done
```
END FILE

FILE: ../escape.txt
```
no
```
END FILE

FILE: brief.md
```
changed the question
```
END FILE

I chose a 5 V supply.
ALL FILES SENT
"""


def test_whole_files_are_taken_from_a_reply_and_nothing_else_is_written(tmp_path):
    (tmp_path / "brief.md").write_text("the question")
    got = wd.web_designer(ask=lambda prompt, files: REPLY)(tmp_path, "Turn 1")
    assert got["ok"] and got["error"] is None and "5 V supply" in got["said"] and got["said"].count("outside what") == 2
    assert (tmp_path / "design/firmware/a/a.ino").read_text() == "#include <HID.h>\nvoid loop() { if (a < b) {} }\n"
    assert (tmp_path / "design/assembly.md").read_text() == "# Steps\n```\nwire it\n```\ndone\n", "code blocks inside a file stay"
    assert (tmp_path / "brief.md").read_text() == "the question" and not (tmp_path.parent / "escape.txt").exists()


def test_a_reply_without_files_or_an_unreachable_page_is_a_failed_turn(tmp_path):
    assert wd.web_designer(ask=lambda p, f: "I would use a pump.")(tmp_path, "x")["error"] == "the reply held no file"

    def down(prompt, files):
        raise RuntimeError("no answer")
    assert not wd.web_designer(ask=down)(tmp_path, "x")["ok"]
    assert wd.web_designer(ask=lambda p, f: REPLY.replace("ALL FILES SENT", ""))(tmp_path, "x")["cut_off"] is True


def test_the_workspace_goes_along_as_ten_files_at_most(tmp_path):
    ws, out = tmp_path / "ws", tmp_path / "out"
    out.mkdir()
    for i in range(14):
        (ws / "design").mkdir(parents=True, exist_ok=True)
        (ws / f"design/f{i}.md").write_text("x" * (i + 1))
    (ws / "results").mkdir()
    for i in range(1, 5):
        (ws / f"results/00{i}.json").write_text("{}")
    (ws / "brief.md").write_text("b")
    (ws / "design/a.step").write_text("solid")
    names = [p.name for p in wd.attachments(ws, out)]
    assert len(names) == 10 and names[0] == "brief.md" and "results__004.json" in names and not any("step" in n for n in names)
    rest = (out / "other_files.txt").read_text()
    assert "design/f0.md" in rest and "results/003.json" in rest and "results/001.json" not in rest


def test_refused_attachments_are_sent_again_as_one_text_file(tmp_path, monkeypatch):
    import subprocess

    from hardware_splicer import web_designer as wd

    files = []
    for name in ("brief.md", "design__machine.json"):
        files.append(tmp_path / name)
        files[-1].write_text(f"inside {name}")
    calls = []

    def run(cmd, **kw):
        calls.append([a for a, b in zip(cmd[1:], cmd) if b == "--attach"])
        ok = len(calls) > 1
        return subprocess.CompletedProcess(cmd, 0 if ok else 1, "reply" if ok else "", "" if ok else "the message was typed but Gemini never accepted it (send did not register)")

    monkeypatch.setattr(wd.subprocess, "run", run)
    ask = wd.argon_ask("neon", "b")
    assert ask("do it", files) == "reply"
    assert len(calls[0]) == 2 and [a.rsplit("/", 1)[1] for a in calls[1]] == ["all_files_1.txt"]
    sent = (tmp_path / "all_files_1.txt").read_text()
    assert "inside brief.md" in sent and "attached file: design__machine.json" in sent
    assert ask("next turn", files) == "reply" and len(calls) == 3, "the next turn is packed from the start"
    assert [a.rsplit("/", 1)[1] for a in calls[2]] == ["all_files_1.txt"]


def test_a_stray_fence_or_a_path_from_outside_the_design_costs_no_try():
    from hardware_splicer import web_designer as wd

    files, refused = wd.parse("""FILE: design/electrical/power_path.cir
```
```spice
V1 in 0 12
```
.end
```
END FILE
FILE: design/machine.json
```json
{"controller": {"sketch": "design/firmware/a/a.ino"}}
```
END FILE
FILE: design/assembly.md
```
Wire it like this:
```text
D2 to the switch
```
Done.
```
END FILE
""")
    assert not refused and files["design/electrical/power_path.cir"] == "V1 in 0 12\n.end\n"
    assert '"sketch": "firmware/a/a.ino"' in files["design/machine.json"]
    assert "```text" in files["design/assembly.md"], "a document may hold a code block"


def test_the_reason_a_web_page_gives_is_not_hidden_by_nodes_own_warning():
    from hardware_splicer.salvage_judge import argon_reason

    said = "argon: the page asks you to sign in again\n(node:12) [DEP0169] DeprecationWarning: `url.parse()` behavior is not standardized and prone to errors that have security implications.\n(Use `node --trace-deprecation ...` to show where the warning was created)\n"
    assert argon_reason(said) == "argon: the page asks you to sign in again" and argon_reason("") == "it gave no reason"
