"""The memory guard: the AI isn't loaded without room for it, stops (and gives its memory back) when the Mac runs
short, and the rules finish the run. Also: a scan and Check Email take turns."""
import sys, os, subprocess, types
APP = sys.argv[1]; sys.path.insert(0, APP); os.chdir(APP)
import common

ok = True
def check(label, got, want):
    global ok
    good = got == want
    ok &= good
    print(("PASS " if good else "FAIL ") + label + (f": {got}" if good else f": got {got}, want {want}"))

GB = 2**30
calls, loaded = [], []
class R:
    ok, status_code, text = True, 200, ""
    def __init__(self, d): self.d = d
    def json(self): return self.d
    def raise_for_status(self): pass
def get(url, **k):
    if url.endswith("/api/ps"):
        return R({"models": [{"name": m} for m in loaded]})
    return R({"models": [{"name": "qwen3:8b", "size": 5.2e9}, {"name": "qwen3:4b", "size": 2.6e9}]})
def post(url, json=None, **k):
    if url.endswith("/api/generate"):
        calls.append("unload"); loaded.clear(); return R({})
    calls.append("ask"); loaded[:] = [json["model"]]
    return R({"message": {"content": '{"x": 1}'}})
common.requests = types.SimpleNamespace(get=get, post=post, exceptions=common.requests.exceptions)
mem = {"available": 12.0, "swap": 0.0, "pressure": 1}
common.mac_memory = lambda: dict(mem) if mem else None
def ai(model="qwen3:8b"):
    calls.clear(); loaded.clear()
    return common.AI({"use_ai": "Yes", "ai_model": model})

a = ai()
check("plenty of memory: on", (a.enabled, a.json("q", {})), (True, {"x": 1}))
mem["available"] = 3.2
a = ai()
check("3.2 GB free (the crash): the big model isn't loaded", (a.enabled, a.json("q", {}), calls), (False, None, []))
check("...and it says why", "not enough free memory" in a.reason, True)
mem["available"] = 6.5
check("6.5 GB: the big model stays off", ai().enabled, False)
check("6.5 GB: the small model fits", ai("qwen3:4b").enabled, True)

mem["available"] = 12.0
a = ai(); a.json("q", {}); a.json("q", {})
mem["pressure"] = 2
check("macOS warns partway: stops and unloads", (a.json("q", {}), a.enabled, calls), (None, False, ["ask", "ask", "unload"]))
check("...and doesn't ask again", (a.json("q", {}), calls.count("ask")), (None, 2))
mem.update(pressure=1)
a = ai(); a.json("q", {}); mem.update(available=5.0, swap=1.5)
check("overflow memory growing: stops", (a.json("q", {}), a.enabled), (None, False))
mem.update(available=12.0, swap=6.0)
a = ai(); a.json("q", {})
check("old overflow use that isn't growing: carries on", a.json("q", {}), {"x": 1})
mem.update(swap=0.0)
a = ai(); mem["available"] = 4.0
check("an app opened between the start and the first question: doesn't load", (a.json("q", {}), calls.count("ask")), (None, 0))
mem.clear()
check("memory can't be read (not a Mac): works as before", ai().json("q", {}), {"x": 1})

# taking turns
import auto_scan, check_email as ce
said = []
auto_scan.log = lambda t, *a: said.append(t)
auto_scan.notify = lambda *a, **k: None
auto_scan.keep_awake = lambda: said.append("STARTED")
other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
common.EMAIL_LOCK.write_text(str(other.pid))
sys.argv = ["auto_scan.py", "--now"]
auto_scan.main()
check("a scan doesn't start while Check Email runs", (any("Check Email is running" in x for x in said), "STARTED" in said), (True, False))
try:
    ce.main(); second = "ran"
except SystemExit as e:
    second = "already running" in str(e)
check("Check Email doesn't run twice at once", second, True)
common.EMAIL_LOCK.unlink()
common.SCAN_LOCK.write_text(str(other.pid))
waits = []
def nap(s):
    waits.append(s)
    if len(waits) == 2:
        other.terminate(); other.wait()
ce.time = types.SimpleNamespace(sleep=nap)
ce.run = lambda: waits.append("run")
ce.main()
check("Check Email waits for a scan, then runs", waits, [5, 5, "run"])
check("its lock is cleared", common.EMAIL_LOCK.exists(), False)
common.EMAIL_LOCK.write_text("999999")
check("a lock left by a crash doesn't block", common.lock_running(common.EMAIL_LOCK), False)

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
