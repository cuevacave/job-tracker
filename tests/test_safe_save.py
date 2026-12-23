"""A save that's cut short never damages the file that was there (item 10b).

Each case runs in its own process on a copy of the app. The cut is a real one: the system refuses to write past a size
limit, so the save stops partway with an error ("full disk"), or the system kills the process there ("crash")."""
import json
import os
import subprocess
import sys

import pytest

FILES = ("review_pending.json", "autoclear.json", "state.json", "watch_state.json", "auto_scan.json", "desc_cache.json",
         "posting_days.json", "email_review.json", "email_ai.jsonl")

CHILD = r'''
import datetime as dt, json, os, resource, signal, sys
app, name, how = sys.argv[1:]
sys.path.insert(0, app); os.chdir(app)
import auto_scan, check_email, common, email_review, posting_days, review
from scanner import records
TODAY = dt.date.today().isoformat()

def clear(tag, n):
    st = {"since": TODAY, "log": [{"stamp": f"{tag}{i}", "n": 1} for i in range(n)]}
    review._clear_state = lambda: st
    review.auto_clear([], {}, None)

def answers(tag, n):
    if tag == "old":
        rows = [{"id": f"old{i}", "model": "m", "date": "2020-01-01" if i % 2 else TODAY, "out": {}} for i in range(400)]
        check_email.AI_ANSWERS.write_text("".join(json.dumps(r) + "\n" for r in rows))
    else:
        check_email.trim_answers()

SAVE = {
    "review_pending.json": lambda t, n: review.save_pending({"decisions": [{"key": f"{t}{i}"} for i in range(n)], "settings": {}}),
    "autoclear.json": clear,
    "state.json": lambda t, n: common.save_state({"seen": [f"{t}{i}" for i in range(n)]}),
    "watch_state.json": lambda t, n: records.save_state({"seen": {f"{t}{i}": TODAY for i in range(n)}, "first_run_done": {}}),
    "auto_scan.json": lambda t, n: auto_scan.save({"runs": [f"{t}{i}" for i in range(n)]}),
    "desc_cache.json": lambda t, n: records._save_desc_cache({f"{t}{i}": {"d": TODAY, "t": "text"} for i in range(n)}),
    "posting_days.json": lambda t, n: posting_days.save({"v": 1, "co": {}, "p": {"c": {f"{t}{i}": {"s": TODAY} for i in range(n)}}}),
    "email_review.json": lambda t, n: email_review.save({"items": {f"{t}{i}": {} for i in range(n)}}),
    "email_ai.jsonl": answers,
}[name]

SAVE("old", 30)
before = open(name, "rb").read()
open("before.bin", "wb").write(before)
if how == "swap":
    def no(*a, **k):
        raise OSError("stopped just before the swap")
    os.replace = no
else:
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL if how == "crash" else signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (1000, resource.RLIM_INFINITY))
try:
    SAVE("new", 5000)
    print("RETURNED")
except OSError as e:
    print("STOPPED", e)
'''


def cut_short(app, name, how):
    p = subprocess.run([sys.executable, "-c", CHILD, str(app), name, how], capture_output=True, text=True, timeout=120)
    if how == "crash":
        assert p.returncode < 0, f"should have been killed mid-save:\n{p.stdout}{p.stderr}"
    else:
        assert p.returncode == 0, p.stderr[-3000:]
        # the description cache may fail quietly (as before); every other failed save is reported
        assert ("RETURNED" if name == "desc_cache.json" else "STOPPED") in p.stdout, p.stdout
    before = (app / "before.bin").read_bytes()
    assert len(before) > 100
    assert (app / name).read_bytes() == before, f"{name} was damaged"


@pytest.mark.parametrize("how", ["full disk", "swap"])
@pytest.mark.parametrize("name", FILES)
def test_failed_save_keeps_the_old_file(fresh_app, name, how):
    cut_short(fresh_app, name, how)
    assert not list(fresh_app.glob("*.tmp")), "a temporary file was left behind"


@pytest.mark.parametrize("name", FILES)
def test_crash_mid_save_keeps_the_old_file(fresh_app, name):
    cut_short(fresh_app, name, "crash")


def test_same_bytes_as_a_plain_save(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(os.path.join(os.path.dirname(__file__), "..", "app"))
    import safe_save
    text = json.dumps({"a": ["é", 1, None], "b": {"c": "line\nbreak"}}, indent=1)
    (tmp_path / "plain.json").write_text(text)
    for _ in range(2):  # a new file, then over an existing one
        safe_save.write_text(tmp_path / "safe.json", text)
        assert (tmp_path / "safe.json").read_bytes() == (tmp_path / "plain.json").read_bytes()
    assert (tmp_path / "safe.json").stat().st_mode == (tmp_path / "plain.json").stat().st_mode
    assert not list(tmp_path.glob("*.tmp"))
