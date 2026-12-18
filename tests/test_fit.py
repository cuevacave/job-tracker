"""Fit: a senior word that's part of a title keyword you asked for doesn't make the title senior (the scan's rule),
and project / program roles are scored on their own keyword list too."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import common  # noqa: E402
import scoring  # noqa: E402
import watcher  # noqa: E402

DEFAULTS = {key: default for key, _, default, _, _, _ in common.SETTINGS}


def settings(**kw):
    s = dict(DEFAULTS)
    s.update(watch_terms="mechanical, associate program manager, program manager I, associate product manager",
             watch_senior_words=scoring.DEFAULT_SENIOR_WORDS, watch_skip_senior="Yes", my_years=2,
             fit_keywords="SolidWorks, GD&T, fixture, injection molding, DFM", fit_core="", fit_common="design, test",
             fit_minus="cloud, firmware", fit_titles="Mechanical Engineer", fit_role_order="")
    s.update(kw)
    return s


PM_POSTING = ("Responsibilities:\nDrive the schedule and milestones for new product launch programs. Work with "
              "cross-functional stakeholders across engineering and manufacturing. Own risk management and budget "
              "tracking through each phase-gate review.\nQualifications:\nBachelor's degree in engineering and 1+ "
              "years of experience. Experience with MS Project or Smartsheet. Familiar with cloud tools. "
              "Strong communication and organization skills across the product lifecycle and launch.")
ENG_POSTING = ("Responsibilities:\nDesign fixtures in SolidWorks and apply GD&T to drawings. Support injection molding "
               "and DFM reviews with suppliers. Our data lives in the cloud.\nQualifications:\nBachelor's degree in "
               "mechanical engineering and 1+ years of experience designing fixtures. SolidWorks required.")


def level(title, s=None):
    return scoring.level_score(1, 2, title, s or settings())


def test_manager_in_a_title_keyword_is_not_senior():
    assert level("Associate Program Manager") == 10.0
    assert level("Technical Program Manager I, Infrastructure") == 10.0
    assert level("Associate Product Manager, Core GI/Dilation") == 10.0


def test_senior_words_still_count():
    assert level("Senior Program Manager") == 1.0  # 'senior' isn't part of any keyword
    assert level("Program Manager II") == 1.0  # no keyword matches: 'manager' counts
    assert level("Laboratory Manager") == 1.0
    assert level("Senior Mechanical Engineer") == 1.0


def test_fit_notes_show_years_not_level_1():
    s = settings()
    score, notes = scoring.fit({"title": "Associate Program Manager", "description": PM_POSTING}, s)
    assert "Level 1 " not in notes and "Level 10" in notes, notes


def test_scan_and_fit_agree():
    s = settings()
    for title in ("Associate Program Manager", "Technical Program Manager I", "Senior Program Manager",
                  "Program Manager II", "Mechanical Engineer", "Senior Mechanical Engineer"):
        ok = watcher.title_ok(title, s, [])[0]
        assert ok == (level(title) != 1.0), title


def test_title_ok_unchanged():
    s = settings()
    assert watcher.title_ok("Associate Program Manager", s, []) == (True, "")
    assert watcher.title_ok("Senior Associate Program Manager", s, []) == (False, "senior: Senior")
    assert watcher.title_ok("Mechanical Lab Manager", s, []) == (False, "skip word: manager")
    assert watcher.title_ok("Quality Engineer", s, []) == (False, "no title keyword")
    assert watcher.title_ok("Quality Engineer", s, ["quality engineer"]) == (True, "")
    assert watcher.title_ok("Quality Engineer", s, ["quality engineer"], only=True) == (True, "")
    assert watcher.title_ok("Mechanical Engineer", s, ["quality engineer"], only=True) == (False, "no title keyword")


def test_pm_role_uses_its_own_keywords():
    s = settings()
    job = {"title": "Associate Program Manager", "description": PM_POSTING}
    score, notes = scoring.fit(job, s)
    assert "schedule" in notes and "stakeholders" in notes, notes
    off, _ = scoring.fit(job, settings(fit_pm_keywords="nothing-matches-this"))
    assert score > off + 3, (score, off)


def test_pm_keywords_dont_count_for_engineering_titles():
    s = settings()
    _, notes = scoring.fit({"title": "Mechanical Engineer", "description": PM_POSTING}, s)
    assert "schedule" not in notes, notes


def test_one_minus_mention_soft_for_pm_only():
    s = settings()
    _, pm_notes = scoring.fit({"title": "Associate Program Manager", "description": PM_POSTING}, s)
    assert "Minus" not in pm_notes, pm_notes
    _, eng_notes = scoring.fit({"title": "Design Engineer", "description": ENG_POSTING}, s)
    assert "Minus: cloud" in eng_notes, eng_notes
    _, title_notes = scoring.fit({"title": "Associate Program Manager, Cloud", "description": PM_POSTING}, s)
    assert "cloud (title)" in title_notes, title_notes


def test_program_planner_is_a_pm_role():
    assert scoring.role_of("Integrated Program Planner Associate", settings()) == "Project / Product Mgmt"


def test_old_role_pm_default_upgrades():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Settings"
    label = next(lab for k, lab, *_ in common.SETTINGS if k == "role_pm")
    ws.append([label, common.OLD_DEFAULTS["role_pm"][0]])
    assert "program planner" in common.read_settings(wb)["role_pm"]
    ws.cell(1, 2).value = "project manager, my own words"
    assert common.read_settings(wb)["role_pm"] == "project manager, my own words"
