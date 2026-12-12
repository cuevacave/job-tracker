"""The requirement readers: years of experience asked, and whether a degree line fits your fields.
Each case is a real posting phrasing with the answer it should get. Add a line here whenever a posting is misread."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import reqcheck as rc  # noqa: E402

MS, BS = 2, 1
YEARS = [  # (posting text, my degree level, years it asks; None = not stated)
 ("Requirements:\n- Bachelor's degree in Mechanical Engineering\n- 8+ years of experience in mechanical design", MS, 8),
 ("Bachelor's degree with 5+ years of experience, or Master's degree with 3+ years of experience", MS, 3),
 ("Bachelor's degree with 5+ years of experience, or Master's degree with 3+ years of experience", BS, 5),
 ("Requires a Bachelor's degree and minimum of 4 years of relevant experience OR advanced degree with a minimum of 2 years", MS, 2),
 ("Bachelor's degree and 4+ years of engineering experience\nOR\nMaster's degree and 2+ years of engineering experience", MS, 2),
 ("BS in ME with 3-5 years of experience in product development", MS, 3),
 ("0-2 years of experience in a hardware role", MS, 0),
 ("Minimum Qualifications:\n- BS in Mechanical Engineering\n- 2+ years of CAD experience\nPreferred Qualifications:\n- 7+ years of experience leading teams", MS, 2),
 ("Five (5) years of professional experience in structural design", MS, 5),
 ("At least three years of industry experience", MS, 3),
 ("5+ years of experience with SolidWorks preferred", MS, None),
 ("Bachelor's degree in engineering or 6 years of equivalent experience", BS, 0),
 ("PhD with 0 years of experience, or Master's with 3 years of experience, or Bachelor's with 6 years of experience", MS, 3),
 ("For over 75 years, our company has led the industry. Bachelor's degree required. 2+ years experience in testing.", MS, 2),
 ("A 4 year degree in engineering and 1+ years of internship experience", MS, 1),
 ("5+ years of mechanical design experience\n2+ years with GD&T", MS, 5),
 ("Must have 10 years of experience", MS, 10),
 ("Bachelor's degree in Computer or Electrical Engineering, Computer Science, or related field and 2+ years of Software Engineering, Hardware Engineering, Systems Engineering, or related work experience.\nOR\nMaster's degree in Computer or Electrical Engineering, Computer Science, or related field and 1+ year of Software Engineering, Hardware Engineering, Systems Engineering, or related work experience.\nOR\nPhD in Computer or Electrical Engineering, Computer Science, or related field.", MS, 1),
 ("Bachelor's degree in Computer or Electrical Engineering, Computer Science, or related field and 2+ years of Software Engineering, Hardware Engineering, Systems Engineering, or related work experience.\nOR\nMaster's degree in Computer or Electrical Engineering, Computer Science, or related field and 1+ year of Software Engineering, Hardware Engineering, Systems Engineering, or related work experience.\nOR\nPhD in Computer or Electrical Engineering, Computer Science, or related field.", BS, 2),
 ("Bachelor's degree in Computer or Electrical Engineering, Computer Science, or related field and 2+ years of Software Engineering, Hardware Engineering, Systems Engineering, or related work experience.\nOR\nMaster's degree in Computer or Electrical Engineering, Computer Science, or related field and 1+ year of Software Engineering, Hardware Engineering, Systems Engineering, or related work experience.\nOR\nPhD in Computer or Electrical Engineering, Computer Science, or related field.\nRequirements\n- 5+ years of mechanical design experience", MS, 5),
 ("4 Year Bachelors BS OR 6+ years equivalent experience", MS, 0),
 ("This role is best suited for candidates with 2.5–5 years of relevant experience in product validation", MS, 2.5),
 ("4-year Bachelor's degree in Mechanical Engineering and 3+ years of experience", MS, 3),
 ("Responsibilities:\nDesign fixtures.\nQualifications:\nBS in Mechanical Engineering\nNo experience required", MS, None),
 ("Three to 5 years of experience in mechanical design", MS, 3),
 ("Up to 4 years of experience in test engineering", MS, 0),
 ("Entry-level through about 4 years of experience", MS, None),
 ("An average of 10+ years with the company, our team is experienced.", MS, None),
 ("5–10 years mechanical design experience with CAD", MS, 5),
 ("Bachelor's degree or 5+ years of relevant experience", MS, 0),
 ("5 years of experience or a Master's degree in Mechanical Engineering", MS, 0),
 ("No experience required with a Bachelor's degree in engineering", MS, None),
 ("2+ years of SolidWorks", MS, 2),
 ("3 years designing fixtures", MS, 3),
 ("Two years of college coursework in physics", MS, None),
 ("Founded 120 years ago, we build bridges.", MS, None),
 ("4 years of hands-on test lab work", MS, 4),
]

FIELDS_DEFAULT = [  # (degree line, result with the starter lists: electrical counts as yours)
 ("Bachelor's Degree in a hardware-focused field (ME, MS, CE, EE, etc.) with 3+ years of industry experience", "ok"),
 ("Bachelor's degree in CS, EE, etc.", "ok"),
 ("Bachelor's degree in Electrical Engineering, Mechanical Engineering, Systems Engineering, Physics, Mechatronics, or a related engineering discipline.", "ok"),
 ("Bachelors Degree", None),
 ("Bachelor's degree in Computer Science or Computer Engineering", "other_only"),
 ("BS in CS, EE, or a related field", "ok"),
 ("BS in Computer Science, Mechanical Engineering, or related field", "ok"),
 ("Bachelor's degree in CS, MechE, Physics, or similar", "ok"),
 ("Bachelor's degree in engineering, computer science, or a quantitative field", "ok"),
 ("BS/MS in Electrical Engineering required", "ok"),
 ("Degree in Electrical and Computer Engineering", "ok"),
 ("BS in Computer Science and 3+ years of software engineering experience", "other_only"),
 ("BS in CS with 2 years of engineering experience", "other_only"),
 ("Bachelor's degree in any technical discipline", "ok"),
 ("Bachelor's degree in Computer Science or related technical field", "leaning"),
 ("3+ years of experience with Python. Strong communication skills.", None),
 ("BS in Mechanical Engineering. Experience with MS Office.", "ok"),
 ("Bachelor's in Information Systems, Business, or related", "leaning"),
]

# a mechanical-only profile (electrical engineering counts as not yours), like the original starter lists
MECH_MINE = ("engineering, mechanical, MechE, ME, BSME, MSME, civil, structural, aerospace, mechatronics, robotics, "
             "manufacturing, industrial, materials, biomedical, chemical, physics, mathematics, math, quantitative field, "
             "technical field, technical degree, technical discipline, STEM")
MECH_OTHER = ("computer science and engineering, electrical and computer engineering, computer science, computer "
              "engineering, software engineering, electrical engineering, information systems, information technology, "
              "computer information systems, CSE, ECE, CompE, CS, EE, CIS, MIS")
FIELDS_MECH = [
    ("Bachelor's degree in CS, EE, etc.", "leaning"),
    ("BS in CS, EE, or a related field", "leaning"),
    ("BS/MS in Electrical Engineering required", "other_only"),
    ("Degree in Electrical and Computer Engineering", "other_only"),
    ("BS in Mechanical Engineering. Experience with MS Office.", "ok"),
]


@pytest.mark.parametrize("text,level,want", YEARS, ids=[t[:50] for t, _, _ in YEARS])
def test_years_asked(text, level, want):
    assert rc.years_required(text, level)[0] == want


@pytest.mark.parametrize("text,want", FIELDS_DEFAULT, ids=[t[:50] for t, _ in FIELDS_DEFAULT])
def test_degree_fields_starter_lists(text, want):
    assert rc.field_check(text, rc.DEFAULT_MY_FIELDS, rc.DEFAULT_OTHER_FIELDS)[0] == want


@pytest.mark.parametrize("text,want", FIELDS_MECH, ids=[t[:50] for t, _ in FIELDS_MECH])
def test_degree_fields_mechanical_profile(text, want):
    assert rc.field_check(text, MECH_MINE, MECH_OTHER)[0] == want


@pytest.mark.parametrize("text,kind", [
    ("Qualifications:\nBS in Computer Science\n2+ years writing production code", "degree"),
    ("Qualifications:\nBS in ME\n5+ years experience", "experience"),
    ("Qualifications:\nBS in ME\nExperience with React is a plus", None),
    ("Qualifications:\nBS in EE or related field\n1+ years in a lab", None),
])
def test_check_filters(text, kind):
    s = {"my_degree": "Master's", "my_years": 2, "watch_max_years": 4}
    assert rc.check(text, s)["kind"] == kind


@pytest.mark.parametrize("my_years,asked,filtered", [(None, 2, True), (1, 2, False), (1, 3, True), (2, 3, False), (2, 4, True)])
def test_years_filter_follows_my_years(my_years, asked, filtered):
    """Blank filter = my years + 2: a posting asking that many or more is filtered."""
    text = f"Requirements:\n- Bachelor's degree in Mechanical Engineering\n- {asked}+ years of experience in product design\n"
    s = {"my_years": my_years} if my_years is not None else {}
    assert bool(rc.check(text, s)["filtered"]) is filtered
