"""One small sample per hiring system: what its site sends (real shape, made-up companies and jobs) and the postings
the reader must get from it. GitHub can't reach the live sites, so this is what catches a broken reader.
JT_APP = another app folder to test instead (used to check the samples against an older version)."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, os.environ.get("JT_APP") or str(Path(__file__).resolve().parents[1] / "app"))
import watcher  # noqa: E402

D = dt.date
TODAY = dt.date.today()
YESTERDAY = TODAY - dt.timedelta(days=1)
NOON = 1796126400  # Dec 1, 2026, 12:00 GMT


def job(id_, title, location, link, posted, text=None, detail=None):
    return {"id": id_, "title": title, "location": location, "link": link, "posted": posted, "text": text, "detail": detail}


ARUP = """<div id="job_list_101" class="job_list_row jlr_Odd "><p><a href="https://jobs.example/jobs/bim-specialist-101" class="job_link font_bold">BIM Specialist</a></p>
<p class="jlr_cat_loc"><span class="font_bold">Location:</span><span class="location"> Madrid, -, Spain </span></p></div>
<div id="job_list_102" class="job_list_row jlr_Even "><p><a href="/jobs/bridge-engineer-102" class="job_link font_bold">Bridge &amp; Civil Engineer</a></p>
<p class="jlr_cat_loc"><span class="font_bold">Location:</span><span class="location"> New York, New York, United States and 2 additional locations </span></p></div>"""

APPLE = "<script>window.data = JSON.parse(" + json.dumps(json.dumps({"loaderData": {"search": {"searchResults": [
    {"id": "PIPE-200600001", "positionId": "200600001", "postingTitle": "Test Engineer", "postDateInGMT": "2026-12-01T00:00:00Z",
     "transformedPostingTitle": "test-engineer", "locations": [{"city": "Austin", "stateProvince": "Texas", "countryName": "United States of America"}]},
    {"id": "PIPE-200600002", "positionId": "200600002", "postingTitle": "Tooling Engineer", "postingDate": "Nov 30, 2026",
     "homeOffice": True, "locations": [{"name": "United States", "countryName": "United States of America"}]}]}}})) + ");</script>"

GOOGLE = "<script nonce=\"x\">AF_initDataCallback({key: 'ds:1', hash: '2', data:" + json.dumps(
    [[["100000000000000001", "Hardware Engineer, Labs", "https://www.google.com/apply?jobId=1", [None, "<ul><li>Build.</li></ul>"],
       [["Mountain View, CA, USA", ["Mountain View, CA, USA"], "Mountain View", None, "CA", "US"],
        ["Austin, TX, USA", ["Austin, TX, USA"], "Austin", None, "TX", "US"]], [NOON, 0]]], None, 1, 20]) + \
    ", sideChannel: {}});</script>"

ICIMS = """<div class="iCIMS_JobsTable"><div class="row"><div class="col-xs-6 header left"><span>US-IL-Niles</span></div>
<a href="https://careers-acme.icims.com/jobs/4001/lab-technician/job?in_iframe=1" class="iCIMS_Anchor"><h3>Lab Technician</h3></a>
<dl><dt>Location</dt><dd>US-IL-Niles</dd><dt>Posted Date</dt><dd>12/1/2026</dd></dl></div></div>"""

SUCCESS = """<span class="paginationLabel">Results <b>1 – 2</b> of <b>40</b></span><table>
<tr class="data-row"><td><span class="jobTitle"><a href="/job/Lakewood-Process-Engineer-CO-80215/120001/" class="jobTitle-link">Process Engineer</a></span></td>
<td><span class="jobLocation">Lakewood, CO, US, 80215</span></td><td><span class="jobDate">Dec 1, 2026</span></td></tr>
<tr class="data-row"><td><span class="jobTitle"><a href="/job/Hamburg-Technician/120002/" class="jobTitle-link">Technician</a></span></td>
<td><span class="jobLocation">Hamburg, DE</span></td><td><span class="jobDate">Nov 30, 2026</span></td></tr></table>"""

PHENOM = "<script>phApp.ddo = " + json.dumps({"eagerLoadRefineSearch": {"totalHits": 55, "data": {"jobs": [
    {"jobId": "P-1", "jobSeqNo": "ACME1", "title": "Systems Engineer", "city": "Boston", "state": "Massachusetts",
     "location": "Boston, Massachusetts, United States of America", "country": "United States of America", "postedDate": "2026-12-01T00:00:00.000+0000"},
    {"jobId": "P-2", "jobSeqNo": "ACME2", "title": "R&D Engineer", "city": "Erlangen", "location": "Erlangen", "country": "Germany",
     "postedDate": "2026-11-30T00:00:00.000+0000"}]}}}) + "; phApp.other = 1;</script>"

RADANCY = {"results": """<ul><li><a href="/en/job/palm-bay/test-engineer/4832/900001" data-job-id="900001">
 <h2>Test Engineer</h2> <span class="results-facet job-category">Engineering</span>
 <span class="results-facet job-location test3">Palm Bay, Brevard, FL</span></a></li></ul>""", "hasJobs": True}

JAZZ = """<ul class="list-group"><li class="list-group-item"><h4 class="list-group-item-heading">
<a href="https://acme.applytojob.com/apply/AbC123/Motion-Engineer?source=x">Motion Engineer</a></h4>
<ul class="list-inline list-group-item-text"><li><i class="fa fa-map-marker"></i> Pittsburgh, PA</li></ul></li></ul>"""

STACK = """<table><tr><th>Title</th><th>Dept</th><th>Location</th></tr>
<tr><td><a href="/x/detail/a2b3c4/aabb">Quality Engineer</a></td><td>Quality</td><td>Buffalo, NY</td></tr></table>"""

CASES = {  # system: (params, {part of the address: what the site sends}, the postings)
    "Apple": ({}, {"": APPLE}, [
        job("200600001", "Test Engineer", "Austin, Texas", "https://jobs.apple.com/en-us/details/200600001/test-engineer", D(2026, 12, 1)),
        job("200600002", "Tooling Engineer", "United States (Remote)", "https://jobs.apple.com/en-us/details/200600002/tooling-engineer", D(2026, 11, 30))]),
    "Google": ({}, {"": GOOGLE}, [
        job("100000000000000001", "Hardware Engineer, Labs", "Mountain View, CA; Austin, TX",
            "https://www.google.com/about/careers/applications/jobs/results/100000000000000001-hardware-engineer-labs", D(2026, 12, 1))]),
    "Workday": ({"host": "acme.wd1.myworkdayjobs.com", "tenant": "acme", "site": "Careers"}, {"": {"total": 2, "jobPostings": [
        {"title": "Design Engineer", "externalPath": "/job/Denver-CO/Design-Engineer_R1", "locationsText": "Denver, CO", "postedOn": "Posted Yesterday"},
        {"title": "Field Engineer", "externalPath": "/job/Remote/Field-Engineer_R2", "locationsText": "3 Locations", "postedOn": "Posted 30+ Days Ago"}]}}, [
        job("/job/Denver-CO/Design-Engineer_R1", "Design Engineer", "Denver, CO",
            "https://acme.wd1.myworkdayjobs.com/Careers/job/Denver-CO/Design-Engineer_R1", YESTERDAY,
            detail="https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Careers/job/Denver-CO/Design-Engineer_R1"),
        job("/job/Remote/Field-Engineer_R2", "Field Engineer", "3 Locations",
            "https://acme.wd1.myworkdayjobs.com/Careers/job/Remote/Field-Engineer_R2", TODAY - dt.timedelta(days=30),
            detail="https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Careers/job/Remote/Field-Engineer_R2")]),
    "Greenhouse": ({"board": "acme"}, {"/boards/acme/jobs": {"jobs": [
        {"id": 7001, "title": " Robotics Engineer ", "location": {"name": "Pittsburgh, PA"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/7001",
         "first_published": "2026-12-01T09:00:00-05:00", "updated_at": "2026-12-05T09:00:00-05:00"},
        {"id": 7002, "title": "Technician", "location": None, "absolute_url": "https://boards.greenhouse.io/acme/jobs/7002", "updated_at": "2026-11-30T09:00:00-05:00"}]}}, [
        job("7001", "Robotics Engineer", "Pittsburgh, PA", "https://boards.greenhouse.io/acme/jobs/7001", D(2026, 12, 1)),
        job("7002", "Technician", "", "https://boards.greenhouse.io/acme/jobs/7002", D(2026, 11, 30))]),
    "Lever": ({"company": "acme", "eu": False}, {"api.lever.co/v0/postings/acme": [
        {"id": "aa-1", "text": "Controls Engineer", "categories": {"location": "Boston, MA"}, "workplaceType": "remote",
         "hostedUrl": "https://jobs.lever.co/acme/aa-1", "createdAt": NOON * 1000}]}, [
        job("aa-1", "Controls Engineer", "Boston, MA (Remote)", "https://jobs.lever.co/acme/aa-1", D(2026, 12, 1))]),
    "Ashby": ({"org": "acme"}, {"/job-board/acme": {"jobs": [
        {"id": "bb-1", "title": "Mechanical Engineer", "location": "San Diego", "isRemote": False, "jobUrl": "https://jobs.ashbyhq.com/acme/bb-1",
         "publishedAt": "2026-12-01T10:00:00.000+00:00"}]}}, [
        job("bb-1", "Mechanical Engineer", "San Diego", "https://jobs.ashbyhq.com/acme/bb-1", D(2026, 12, 1))]),
    "SmartRecruiters": ({"company": "Acme"}, {"/companies/Acme/postings": {"totalFound": 2, "content": [
        {"id": "501", "name": "Project Engineer", "location": {"city": "Denver", "region": "CO", "country": "us"}, "releasedDate": "2026-12-01T00:00:00.000Z"},
        {"id": "502", "name": "Planner", "location": {"city": "Leeds", "region": "", "country": "gb", "remote": True}, "releasedDate": "2026-11-30T00:00:00.000Z"}]}}, [
        job("501", "Project Engineer", "Denver, CO", "https://jobs.smartrecruiters.com/Acme/501", D(2026, 12, 1)),
        job("502", "Planner", "Leeds, GB (Remote)", "https://jobs.smartrecruiters.com/Acme/502", D(2026, 11, 30))]),
    "Eightfold": ({"host": "acme.eightfold.ai", "domain": "acme.com"}, {"/api/apply/v2/jobs": {"count": 1, "positions": [
        {"id": 8001, "name": "Process Engineer", "locations": ["San Diego, California, United States of America", "USA-CA-Irvine-AA"],
         "canonicalPositionUrl": "https://acme.eightfold.ai/careers/job/8001", "t_create": NOON}]}}, [
        job("8001", "Process Engineer", "San Diego, California; Irvine, CA", "https://acme.eightfold.ai/careers/job/8001", D(2026, 12, 1))]),
    "Jibe": ({"host": "careers.acme.edu"}, {"/api/jobs": {"totalCount": 1, "jobs": [{"data": {
        "slug": "3001", "title": "Research Engineer", "full_location": "Laurel, Maryland", "country": "United States",
        "posted_date": "2026-12-01T00:00:00+0000", "description": "<p>Build&nbsp;things.</p><ul><li>Test them</li></ul>", "qualifications": "<p>BS degree</p>"}}]}}, [
        job("3001", "Research Engineer", "Laurel, Maryland", "https://careers.acme.edu/jobs/3001?lang=en-us", D(2026, 12, 1),
            text="Build things.\n- Test them\nBS degree")]),
    "Amazon": ({}, {"/en/search.json": {"hits": 1, "jobs": [
        {"id": "uuid-1", "id_icims": "2900001", "title": "Hardware Engineer", "normalized_location": "Seattle, WA, USA",
         "job_path": "/en/jobs/2900001/hardware-engineer", "posted_date": "December  1, 2026", "description": "Build robots.<br/>Test robots.",
         "basic_qualifications": "- BS degree"}]}}, [
        job("2900001", "Hardware Engineer", "Seattle, WA", "https://www.amazon.jobs/en/jobs/2900001/hardware-engineer", D(2026, 12, 1),
            text="Build robots.\nTest robots.\n- BS degree")]),
    "Radancy": ({"host": "careers.acme.com", "path": "/en/search-jobs/results"}, {"/en/search-jobs/results": RADANCY}, [
        job("900001", "Test Engineer", "Palm Bay, FL", "https://careers.acme.com/en/job/palm-bay/test-engineer/4832/900001", None)]),
    "JazzHR": ({"sub": "acme"}, {"acme.applytojob.com/apply": JAZZ}, [
        job("AbC123", "Motion Engineer", "Pittsburgh, PA", "https://acme.applytojob.com/apply/AbC123/Motion-Engineer", None)]),
    "ApplicantStack": ({"host": "acme.applicantstack.com"}, {"/x/openings": STACK}, [
        job("a2b3c4", "Quality Engineer", "Buffalo, NY", "https://acme.applicantstack.com/x/detail/a2b3c4/aabb", None)]),
    "Daedalus": ({}, {"/employment": '<div class="opportunity"><a class="opportunity-title" href="/employment/12">Industrial Designer</a></div>'}, [
        job("12", "Industrial Designer", "Pittsburgh, PA", "https://daed.com/employment/12", None)]),
    "SuccessFactors": ({"host": "jobs.acme.com", "prefix": ""}, {"/search/": SUCCESS}, [
        job("120001", "Process Engineer", "Lakewood, CO", "https://jobs.acme.com/job/Lakewood-Process-Engineer-CO-80215/120001/", D(2026, 12, 1)),
        job("120002", "Technician", "Hamburg, DE", "https://jobs.acme.com/job/Hamburg-Technician/120002/", D(2026, 11, 30))]),
    "Phenom": ({"host": "careers.acme.com", "loc": "/us/en", "q": "qcountry=US"}, {"/us/en/search-results": PHENOM}, [
        job("P-1", "Systems Engineer", "Boston, Massachusetts", "https://careers.acme.com/us/en/job/P-1/Systems-Engineer", D(2026, 12, 1)),
        job("P-2", "R&D Engineer", "Erlangen, Germany", "https://careers.acme.com/us/en/job/P-2/R-D-Engineer", D(2026, 11, 30))]),
    "iCIMS": ({"host": "careers-acme.icims.com"}, {"/jobs/search": ICIMS}, [
        job("4001", "Lab Technician", "Niles, IL", "https://careers-acme.icims.com/jobs/4001/lab-technician/job", D(2026, 12, 1))]),
    "Oracle": ({"host": "acme.fa.us2.oraclecloud.com", "site": "CX_1", "ui": "/hcmUI/CandidateExperience/en/sites"}, {
        "/recruitingCEJobRequisitions": {"items": [{"TotalJobsCount": 1, "requisitionList": [
            {"Id": "6001", "Title": "Validation Engineer", "PrimaryLocation": "Marlborough, MA, United States",
             "secondaryLocations": [{"Name": "San Diego, CA, United States"}], "PostedDate": "2026-12-01"}]}]}}, [
        job("6001", "Validation Engineer", "Marlborough, MA; San Diego, CA",
            "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/6001", D(2026, 12, 1))]),
    "BambooHR": ({"sub": "acme"}, {"/careers/list": {"result": [
        {"id": "31", "jobOpeningName": "Assembly Technician", "location": {"city": "Buffalo", "state": "New York"}, "datePosted": "2026-12-01"},
        {"id": "32", "jobOpeningName": "Buyer", "location": {}, "isRemote": True}]}}, [
        job("31", "Assembly Technician", "Buffalo, New York", "https://acme.bamboohr.com/careers/31", D(2026, 12, 1)),
        job("32", "Buyer", "(Remote)", "https://acme.bamboohr.com/careers/32", None)]),
    "Rippling": ({"slug": "acme"}, {"/board/acme/jobs": [
        {"uuid": "cc-1", "name": "Manufacturing Engineer", "workLocation": {"id": "x", "label": "Hawthorne, CA"},
         "url": "https://ats.rippling.com/acme/jobs/cc-1", "createdOn": "2026-12-01T00:00:00Z"}]}, [
        job("cc-1", "Manufacturing Engineer", "Hawthorne, CA", "https://ats.rippling.com/acme/jobs/cc-1", D(2026, 12, 1))]),
    "Paylocity": ({"guid": "00000000-0000-0000-0000-000000000001"}, {"/Recruiting/Jobs/All/": "<script>window.pageData = " + json.dumps(
        {"Jobs": [{"JobId": 2001, "JobTitle": "Machinist", "LocationName": "Erie, PA", "PublishedDate": "2026-12-01T08:00:00-05:00"},
                  {"JobId": 2002, "JobTitle": "Estimator", "JobLocation": {"City": "Reno", "State": "NV"}, "IsRemote": True}]}) + ";</script>"}, [
        job("2001", "Machinist", "Erie, PA", "https://recruiting.paylocity.com/Recruiting/Jobs/Details/2001", D(2026, 12, 1)),
        job("2002", "Estimator", "Reno, NV (Remote)", "https://recruiting.paylocity.com/Recruiting/Jobs/Details/2002", None)]),
    "Breezy": ({"sub": "acme"}, {"acme.breezy.hr/json": [
        {"id": "dd1", "friendly_id": "dd1-engineer", "name": "Robotics Engineer", "url": "https://acme.breezy.hr/p/dd1-engineer", "published_date": "2026-12-01T00:00:00.000Z",
         "location": {"country": {"name": "United States"}, "state": {"id": "PA"}, "city": "Pittsburgh", "name": "Pittsburgh, PA"}}]}, [
        job("dd1", "Robotics Engineer", "Pittsburgh, PA", "https://acme.breezy.hr/p/dd1-engineer", D(2026, 12, 1))]),
    "Arup": ({"path": "/latest-jobs"}, {"": ARUP}, [
        job("101", "BIM Specialist", "Madrid, Spain", "https://jobs.example/jobs/bim-specialist-101", None),
        job("102", "Bridge & Civil Engineer", "New York, New York (+2 more)", "https://jobs.arup.com/jobs/bridge-engineer-102", None)]),
}

PCSX = ({"host": "acme.eightfold.ai", "domain": "acme.com"}, {"/api/pcsx/search": {"status": 200, "data": {"count": 2, "positions": [
    {"id": 8101, "name": "Test Engineer", "standardizedLocations": ["Austin, TX, US"], "positionUrl": "/careers/job/8101", "postedTs": NOON},
    {"id": 8102, "name": "Technician", "locations": ["Reno, NV, US"], "positionUrl": "/careers/job/8102", "postedTs": NOON - 86400}]}}}, [
    job("8101", "Test Engineer", "Austin, TX", "https://acme.eightfold.ai/careers/job/8101", D(2026, 12, 1)),
    job("8102", "Technician", "Reno, NV", "https://acme.eightfold.ai/careers/job/8102", D(2026, 11, 30))])


@pytest.fixture
def site(monkeypatch, tmp_path):
    """Answers every request from the sample; an address it doesn't have is a 403."""
    pages = {}

    def request(self, method, url, params=None, **kw):
        r = requests.Response()
        r.url, r.encoding = url, "utf-8"
        body = next((b for part, b in pages.items() if part in url), None)
        r.status_code = 403 if body is None else 200
        r._content = (body if isinstance(body, str) else json.dumps(body)).encode()
        return r
    monkeypatch.setattr(requests.Session, "request", request)
    monkeypatch.setattr("time.sleep", lambda s: None)
    for mod in [m for n, m in sys.modules.items() if n == "watcher" or n.startswith("scanner")]:
        if hasattr(mod, "DEBUG_DIR"):
            monkeypatch.setattr(mod, "DEBUG_DIR", tmp_path)
    watcher.CTX.window_days, watcher.CTX.walk_only, watcher.CTX.full_read = 3650, False, False
    watcher.CTX.d = {"note": {}, "board": {}, "walk": {}, "order": {}}
    return pages


def read(system, params):
    return [{"id": p["id"], "title": p["title"], "location": p["location"], "link": p["link"], "posted": p["posted"],
             "text": p.get("text", p.get("_desc")), "detail": p.get("detail", p.get("_wd_detail"))}
            for p in watcher.FETCH[system](params, [])]


def test_every_system_has_a_sample():
    assert set(CASES) == set(watcher.FETCH)


@pytest.mark.parametrize("system", CASES)
def test_reader(system, site):
    params, pages, want = CASES[system]
    site.update(pages)
    assert read(system, params) == want


def test_newer_eightfold_feed(site):
    """Companies moved to the newer feed answer 403 on the older one."""
    params, pages, want = PCSX
    site.update(pages)
    assert read("Eightfold", params) == want
