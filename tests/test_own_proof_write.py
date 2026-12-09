"""a run's record names only outside changes: the red proof the runner itself
grows with a pin's code (`Order.kept`) is chained like any proof it writes, so
a question after the patcher is carried on by the line the handoff prints and
by the leg an answer starts, neither of them with --force. the check itself
stays: a red-proof.json unlike the hash its line carries is still named."""
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from agentweft.guardrails import redorder
from agentweft.runner import chain, door, manifest, stops
from test_manifest_resume import a_flow, asking, folders, run
from test_redorder_resume import DONE, PINNED_IMPORT, first_leg, running
from test_redorder_resume import folders as folders_now

NL = chr(10)
RECORD = Path(__file__).parent / "fixtures" / "own-proof-write" / "record.json"


def recorded():
    return json.loads(RECORD.read_text(encoding="utf-8"))


def as_saved(value):
    """-> the bytes `Order.save` wrote on the machine the record came from:
    write_text there turns each newline into CRLF."""
    return json.dumps(value, indent=1, sort_keys=True).replace(
        NL, chr(13) + NL).encode("utf-8")


def a_record(folder, proof, chained):
    folder.mkdir(parents=True)
    (folder / "start-snapshot.json").write_bytes(b"{}")
    (folder / "red-proof.json").write_bytes(proof)
    files = {"start-snapshot.json": manifest.of_file(
        folder / "start-snapshot.json"), "red-proof.json": chained}
    one = json.dumps({"seq": 1, "step": "worker.md",
                      "chain": {"prev": None, "files": files}})
    two = json.dumps({"seq": 2, "step": "patcher.md",
                      "chain": {"prev": chain.digest(one), "files": files}})
    (folder / "steps.jsonl").write_bytes((one + NL + two + NL).encode("utf-8"))


def test_the_kept_record_breaks_only_on_the_runners_own_kept_field(tmp_path):
    got = recorded()
    proof = as_saved(got["red_proof"])
    assert manifest.sha(proof) == got["now"]
    without = json.loads(json.dumps(got["red_proof"]))
    del without["proof"]["kept"]
    assert manifest.sha(as_saved(without)) == got["chained"]
    a_record(tmp_path / "run", proof, got["chained"])
    assert chain.verify(tmp_path / "run").broken == (
        "red-proof.json was changed after line 2 (seq 2, patcher.md) was"
        " written")


def test_a_proof_the_runner_grew_with_a_pin_is_chained(tmp_path, monkeypatch):
    place, first = first_leg(tmp_path, monkeypatch, PINNED_IMPORT)
    assert "kept" in json.loads((first / "red-proof.json").read_text(
        encoding="utf-8"))["proof"]
    assert chain.verify(first).broken is None


def test_a_step_s_edit_of_the_start_snapshot_is_not_taken_in_with_the_proof(
        tmp_path, monkeypatch):
    real = redorder.Order.kept

    def edited_then_kept(self, step, results):
        if step == "patcher.md":
            snap = folders_now()[-1] / "start-snapshot.json"
            snap.write_bytes(snap.read_bytes() + b" ")
        return real(self, step, results)

    monkeypatch.setattr(redorder.Order, "kept", edited_then_kept)
    place, first = first_leg(tmp_path, monkeypatch, PINNED_IMPORT)
    assert "kept" in json.loads((first / "red-proof.json").read_text(
        encoding="utf-8"))["proof"]
    assert (chain.verify(first).broken or "").startswith(
        "start-snapshot.json was changed after")


def test_the_question_after_the_patcher_is_carried_on_without_force(
        tmp_path, monkeypatch, capsys):
    place, first = first_leg(tmp_path, monkeypatch, PINNED_IMPORT)
    capsys.readouterr()
    code, called = running(tmp_path, monkeypatch, place, {
        "patcher.md": ({}, DONE)}, "--resume", first.name, "--answer",
        "0, the same as sum([])", force=False)
    assert "does not hold" not in capsys.readouterr().out
    assert "patcher.md" in called, called
    assert code == stops.EXIT_OK


def test_an_outside_change_to_the_proof_still_refuses_without_force(
        tmp_path, monkeypatch, capsys):
    place, first = first_leg(tmp_path, monkeypatch, PINNED_IMPORT)
    proof = first / "red-proof.json"
    proof.write_text(proof.read_text(encoding="utf-8").replace(
        '"skip": ""', '"skip": "edited"'), encoding="utf-8")
    capsys.readouterr()
    code, called = running(tmp_path, monkeypatch, place, {
        "patcher.md": ({}, DONE)}, "--resume", first.name, "--answer",
        "0", force=False)
    assert "red-proof.json was changed" in capsys.readouterr().out
    assert called == [] and code == 1


def not_today():
    days = ("monday", "tuesday", "wednesday", "thursday", "friday",
            "saturday", "sunday")
    return days[(datetime.date.today().weekday() + 1) % 7]


def colour(step, prompt):
    if step == "b.md" and "blue" not in prompt:
        return "NEEDS: which colour?" + NL
    return "done by " + step + NL


def test_a_scheduled_run_is_carried_on_off_its_day_without_force(
        tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "weekly", [("a", []), ("b", [])],
           tail="schedule: " + not_today() + NL)
    asked = asking(monkeypatch, colour)
    assert run(monkeypatch, "weekly", "--force") == \
        stops.exit_code(stops.WAITING[0])
    [first] = folders(tmp_path)
    del asked[:]
    assert run(monkeypatch, "weekly", "--resume", first.name, "--answer",
               "blue") == stops.EXIT_OK
    assert [s for s, _ in asked if s == "b.md"] == ["b.md"]


def started_argv(tmp_path, monkeypatch, flow):
    got = []
    monkeypatch.setattr(door, "spawn", lambda argv, *a: got.append(argv) or 0)
    door.start(flow, task="t")
    return got[0]


def test_the_door_starts_a_flow_with_no_schedule_without_force(
        tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "plain", [("a", [])])
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    assert "--force" not in started_argv(tmp_path, monkeypatch, "plain")


def test_the_door_starts_a_flow_off_its_day_with_force(tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "weekly", [("a", [])],
           tail="schedule: " + not_today() + NL)
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    assert "--force" in started_argv(tmp_path, monkeypatch, "weekly")
