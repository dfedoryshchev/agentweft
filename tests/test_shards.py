"""ci runs the suite in shards (tests/shards.py): every test file is in one,
and the workflow runs them all."""
import json
import re
from pathlib import Path

import pytest
import yaml

import shards

WORKFLOW = Path(".github") / "workflows" / "tests.yml"
SHARD = re.compile(r"tests/shards\.py \$\{\{ matrix\.shard \}\}/(\d+)")


@pytest.mark.parametrize("count", [1, 2, 3, 7])
def test_the_shards_hold_every_test_file_once(count):
    times = json.loads(shards.TIMES.read_text(encoding="utf-8"))
    files = shards.test_files()
    assert "test_shards.py" in files
    held = shards.split(files, times, count)
    assert len(held) == count
    assert sorted(f for s in held for f in s) == files


def test_a_file_with_no_time_yet_is_in_a_shard_and_one_gone_is_in_none():
    times = {"test_a.py": 9.0, "test_b.py": 1.0, "test_gone.py": 50.0}
    held = shards.split(["test_a.py", "test_b.py", "test_new.py"], times, 2)
    assert held == [["test_a.py"], ["test_b.py", "test_new.py"]]


def test_the_slowest_files_are_spread():
    times = {"test_%d.py" % n: float(n) for n in range(1, 41)}
    held = shards.split(sorted(times), times, 4)
    sums = [sum(times[f] for f in s) for s in held]
    assert max(sums) - min(sums) <= 2


def test_times_are_read_from_junit_files_by_test_file(tmp_path):
    results = []
    for n, said in enumerate([
            '<testcase classname="tests.test_a" name="x" time="1.26"/>'
            '<testcase classname="tests.test_a.TestB" name="y" time="2"/>',
            '<testcase classname="tests.test_c" name="z" time="0.04"/>']):
        results.append(tmp_path / (str(n) + ".xml"))
        results[-1].write_text("<testsuites><testsuite>" + said
                               + "</testsuite></testsuites>",
                               encoding="utf-8")
    assert shards.recorded(results) == {"test_a.py": 3.3, "test_c.py": 0.0}


def test_the_workflow_runs_every_shard_of_the_count_it_splits_by():
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    split = 0
    for name, job in jobs.items():
        runs = " ".join(s.get("run", "") for s in job["steps"])
        counts = SHARD.findall(runs)
        if "shard" in job.get("strategy", {}).get("matrix", {}):
            split += 1
            [count] = counts
            assert job["strategy"]["matrix"]["shard"] == list(
                range(1, int(count) + 1)), name
        else:
            assert "shards.py" not in runs, name
    assert split


@pytest.mark.parametrize("argv", [[], ["0/3"], ["4/3"], ["1"], ["a/b"],
                                  ["1/3", "2/3"], ["--record"]])
def test_a_shard_that_is_none_is_refused(argv, capsys):
    assert shards.main(argv) == 2
    assert capsys.readouterr().out == ""
