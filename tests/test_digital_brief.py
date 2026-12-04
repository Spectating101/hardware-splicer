import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from hardware_splicer import digital_brief
from hardware_splicer.digital_engine import DigitalStudyEngine
from hardware_splicer.digital_project_api import create_digital_project_router


def response(**changes):
    data = {"status": "build", "case_id": "ender3-penplotter", "requirements": {"pen_lift_mm": 4},
            "explanation": "Use the reference Ender-3 carriage.", "drawing": [[[10, 10], [30, 50]]]}
    return {"ok": True, "provider": "test", "content": json.dumps({**data, **changes})}


def test_prompt_accepts_checked_polylines(monkeypatch):
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **kw: response())
    plan = digital_brief.interpret_brief("Make a pen plotter and draw a line.")
    assert plan["drawing"] == [[[10, 10], [30, 50]]]
    assert plan["requirements"] == {"pen_lift_mm": 4}


def test_goal_and_short_reply_resolve_pinned_board_without_measured_prompt(monkeypatch):
    dialogue = [{"user": "Loose boards slide under my lens.", "reply": "Which bare board?"}]
    def select(prompt, **kwargs):
        assert json.loads(prompt)["previous_exchanges"] == dialogue
        return response(case_id="rectangular-pcb-nest", board_reference="max9744", requirements={}, drawing=None)
    monkeypatch.setattr(digital_brief, "call_llm_chat", select)
    plan = digital_brief.interpret_brief("It says MAX 9744.", conversation=dialogue)
    assert plan["requirements"]["hole_pitch_x_mm"] == 48.26
    assert plan["requirements"]["hole_diameter_mm"] == 2.5
    assert plan["layout_evidence"]["source"]["revision"] == "8df09f97bcc66b78a54ca049957f7637fdd513c0"
    assert plan["conversation"] == dialogue


def test_suggested_part_is_not_evidence_of_a_user_board(monkeypatch):
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **k: response(
        case_id="rectangular-pcb-nest", board_reference="max9744", requirements={}, drawing=None))
    with pytest.raises(digital_brief.BriefProviderError, match="not named"):
        digital_brief.interpret_brief("I don't know.", conversation=[
            {"user": "Make an inspection jig.", "reply": "Does the board say MAX9744?"}])


@pytest.mark.parametrize("board,name,settings,status", [
    ("pygamer", "PyGamer", {}, "proposal"),
    ("feather-m4-express", "Feather M4 Express", {}, "proposal"),
    ("max9744", "MAX9744", {"hole_diameter_mm": 3}, "needs_detail"),
])
def test_incompatible_reference_never_builds(monkeypatch, board, name, settings, status):
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **k: response(
        case_id="rectangular-pcb-nest", board_reference=board, requirements=settings, drawing=None))
    plan = digital_brief.interpret_brief(f"I need to inspect my {name} under a magnifier.")
    assert plan["status"] == status and plan["case_id"] is None and not plan["requirements"]


def test_measured_pcb_request_and_clearance_edit_work_without_provider(monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("A complete measurement sentence should run locally")
    monkeypatch.setattr(digital_brief, "call_llm_chat", offline)
    plan = digital_brief.interpret_brief("Build a PCB inspection fixture for a 68 × 42 mm board with four "
                                        "3 mm holes on a centred 56 by 30 mm pattern.")
    settings = plan["requirements"]
    assert settings == {"board_width_mm": 68, "board_depth_mm": 42, "hole_pitch_x_mm": 56,
                        "hole_pitch_y_mm": 30, "hole_diameter_mm": 3}
    current = {"case_id": plan["case_id"], "requirements": settings}
    change = digital_brief.interpret_brief("Set the underside clearance to 9.5 mm.", current=current)
    assert change["requirements"] == {"underside_clearance_mm": 9.5}


def test_measured_nest_rejects_supports_outside_the_board():
    with pytest.raises(ValueError, match="support shoulders"):
        digital_brief.interpret_brief("Make a PCB inspection nest for a 50 x 35 mm board with four "
                                     "3 mm holes on a centered 48 x 30 mm pattern.")


def test_extra_requests_are_never_dropped_by_local_measurement_route(monkeypatch):
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **kw: response(
        status="unsupported", case_id=None, requirements={}, drawing=None, explanation="No powered clamps."))
    plan = digital_brief.interpret_brief("Make a PCB inspection nest for a 68 x 42 mm board with four "
                                        "3 mm holes on a centered 56 x 30 mm pattern and add powered clamps.")
    assert plan["status"] == "unsupported" and plan["provider"] == "test"


def test_freeform_nest_requires_board_measurements(monkeypatch):
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **kw: response(
        case_id="rectangular-pcb-nest", requirements={"board_width_mm": 68}, drawing=None))
    plan = digital_brief.interpret_brief("I need a fixture for a 68 mm wide rectangular board.")
    assert plan["status"] == "needs_detail" and "hole diameter" in plan["explanation"]


def test_malformed_provider_reply_gets_one_retry_before_starting_a_build(monkeypatch):
    replies = iter([{"ok": False, "error": "copilot_cli_invalid_json"}, response()])
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **kw: next(replies))
    assert digital_brief.interpret_brief("Draw a line on my Ender-3.")["status"] == "build"


@pytest.mark.parametrize("changes", [
    {"case_id": "unknown"}, {"case_id": "fielddeck-5"}, {"requirements": {"pen_lift_mm": 40}},
    {"status": "unsupported"}, {"drawing": [[[0, 0], [101, 0]]]},
    {"drawing": [[[5, 5], [5, 5]]]}, {"drawing": "run some code"},
])
def test_invalid_model_output_cannot_start_build(monkeypatch, changes):
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **kw: response(**changes))
    with pytest.raises((ValueError, digital_brief.BriefProviderError)):
        digital_brief.interpret_brief("Describe a device.")


def test_unresolved_http_prompt_creates_no_project(tmp_path, monkeypatch):
    monkeypatch.setattr(digital_brief, "call_llm_chat", lambda *a, **kw: response(
        status="needs_detail", case_id=None, requirements={}, drawing=None,
        explanation="Which donor printer should the adapter fit?"))
    with DigitalStudyEngine(project_root=tmp_path / "projects", job_db=tmp_path / "jobs.db") as engine:
        app = FastAPI()
        app.include_router(create_digital_project_router(engine.projects, engine.backend))
        result = TestClient(app).post("/v1/digital/prompt", json={"brief": "Adapt my printer."})
        assert result.status_code == 200
        assert result.json()["project"] is None
        assert not list(engine.projects.root.glob("digital-*"))


def test_followup_supplies_the_archived_drawing_and_settings(tmp_path, monkeypatch):
    from hardware_splicer import digital_cases as cases, digital_project as digital

    drawing = [[[10, 10], [30, 50]]]
    path = tmp_path / cases.DRAWING
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(drawing))
    requirements = cases.registered("ender3-penplotter").defaults()
    seal = {"case_id": "ender3-penplotter", "summary": {"requirements": requirements},
            "artifact_sha256": {cases.DRAWING: "verified"}}
    envelope = {"revision": 1, "snapshot": {"designBrief": {"brief": "Draw a single line."}}}
    monkeypatch.setattr(digital, "validated_run", lambda *args: (envelope, tmp_path, seal))
    def interpret(brief, *, current):
        assert current["drawing"] == drawing
        assert current["requirements"] == requirements
        assert current["previous_brief"] == "Draw a single line."
        return {"status": "build", "requirements": {}, "drawing": None}

    monkeypatch.setattr(digital_brief, "interpret_brief", interpret)
    with DigitalStudyEngine(project_root=tmp_path / "projects", job_db=tmp_path / "jobs.db") as engine:
        assert engine.from_prompt("Keep this drawing.", project_id="plotter")["unchanged"]


def test_provider_failure_exposes_only_an_error_code(monkeypatch):
    import pytest
    from hardware_splicer import digital_brief

    monkeypatch.setattr(digital_brief, "call_llm_chat",
                        lambda *a, **k: {"ok": False, "error": "Traceback /home/user/.config/token=abc"})
    with pytest.raises(digital_brief.BriefProviderError) as caught:
        digital_brief.interpret_brief("A small pen plotter")
    assert str(caught.value) == "Design brief provider unavailable: unknown"
