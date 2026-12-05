from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from jobagent.db.models import Application, Base, Job, JobStatus
from jobagent.tracking.outcomes import classify, mail_query, sync


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    s = sessionmaker(bind=engine)()
    yield s
    s.close()


def add(session, company, title, applied="2026-10-01", status=JobStatus.APPLIED, req=None, notes=None):
    n = session.query(Job).count() + 1
    job = Job(company_name=company, title=title, description="d", canonical_url=f"https://x/{n}",
              application_url=f"https://x/{n}", source_ats="greenhouse", status=status, external_req_id=req)
    session.add(job)
    session.flush()
    app = Application(job_id=job.id, status=status, notes=notes,
                      applied_date=datetime.fromisoformat(applied).replace(tzinfo=timezone.utc))
    session.add(app)
    session.commit()
    return app


def mail(sender, subject, body, id="m1", date="2026-11-20T10:00:00+00:00"):
    return {"id": id, "date": date, "from": sender, "subject": subject, "body": body}


REJECTION = ("Thank you for your interest in the Mechanical Engineer position at Freeform. After careful "
             "review, we have decided to move forward with other candidates whose experience more closely matches.")
RECEIPT = ("Thank you for applying! Our team will review your application, and if your background is a match, "
           "a recruiter will reach out to schedule an interview.")
INVITE = "We'd like to invite you to a 30-minute phone screen. Please share your availability for a call next week."


@pytest.mark.parametrize("subject,body,expected", [
    ("Update on your application", REJECTION, "rejected"),
    ("Update from Muon Space", "Unfortunately, we will not be moving forward with your application at this time.", "rejected"),
    ("Your application", "We regret to inform you that the position has been filled.", "rejected"),
    ("Regarding Your Application", "You have not been selected for this position.", "rejected"),
    ("Thank you for applying to Rocket Lab", RECEIPT, None),
    ("We received your application", "Thanks for applying. We will be in touch about next steps.", None),
    ("Next steps", INVITE, "interview"),
    ("Interview invitation - Test Engineer", "Please pick a time below.", "interview"),
    ("Following up", "After your interview, we decided to move forward with other candidates.", "rejected"),
    ("Update on your Zipline application", "After careful review, we've decided not to move forward with your candidacy for this position at this time.", "rejected"),
    ("Application Status Update", "Unfortunately, we have decided to not move forward with your application.", "rejected"),
    ("Amazon application: Status update", "Unfortunately at this time, we are unable to move forward with your application.", "rejected"),
    ("Your Application to Anduril", "We've received your application. Let's stay connected. If this role isn't the right fit, that doesn't mean the conversation is over.", None),
    ("Regarding Your Application", "Should your application be successful, a member of our team will contact you shortly. If, however, you are not contacted within 30 days, please consider that your application has not been successful.", None),
    ("ME Internship Interview #2 - Alex Rivera", "Mechanical Engineering Internship - In person interview Friday, December 4th at 11:30 am", "interview"),
])
def test_classify(subject, body, expected):
    assert classify(subject, body) == expected


def test_rejection_naming_the_title_is_recorded(session):
    app = add(session, "Freeform", "Mechanical Engineer")
    add(session, "Freeform", "Manufacturing Engineer")
    out = sync(session, [mail("Freeform <no-reply@us.greenhouse-mail.io>",
                              "Update on your application to the Mechanical Engineer position at Freeform", REJECTION)])
    assert [r["job_id"] for r in out["recorded"]] == [app.job_id]
    session.refresh(app)
    assert app.status == JobStatus.REJECTED and app.job.status == JobStatus.REJECTED
    assert "m1" in app.notes


def test_only_application_at_employer_is_recorded_without_a_title(session):
    app = add(session, "Muon Space", "Mechanical Design Engineer")
    out = sync(session, [mail("Muon Space <no-reply@us.greenhouse-mail.io>", "Update from Muon Space",
                              "Unfortunately, we will not be moving forward with your application.")])
    assert out["recorded"][0]["matched_by"] == "only application at this employer"
    session.refresh(app)
    assert app.status == JobStatus.REJECTED


def test_two_applications_and_no_title_go_to_review(session):
    a = add(session, "Anduril", "Mechanical Engineer")
    b = add(session, "Anduril", "Test Engineer")
    out = sync(session, [mail("no-reply@anduril.com", "Your Application to Anduril",
                              "We have decided to move forward with other candidates.")])
    assert not out["recorded"] and out["review"]
    session.refresh(a); session.refresh(b)
    assert a.status == b.status == JobStatus.APPLIED


def test_level_mismatch_is_not_a_title_match(session):
    add(session, "RTX", "Mechanical Engineer I")
    add(session, "RTX", "Mechanical Engineer II")
    out = sync(session, [mail("RTX Careers <careers@rtx.com>", "Your RTX application",
                              "Regarding Mechanical Engineer II: we are moving forward with other candidates.")])
    assert [r["title"] for r in out["recorded"]] == ["Mechanical Engineer II"]


def test_company_named_only_in_body_does_not_match(session):
    add(session, "Vast Space", "Propulsion Engineer")
    out = sync(session, [mail("newsletter@substack.com", "December briefing",
                              "Vast plans... unfortunately we will not be moving forward with the vote.")])
    assert not out["recorded"] and not out["review"]


def test_reply_before_application_is_ignored(session):
    add(session, "Zipline", "Mechanical Engineer", applied="2026-11-25")
    out = sync(session, [mail("no-reply@flyzipline.com", "Update on your Zipline application",
                              "We will not be moving forward.", date="2026-11-20T00:00:00+00:00")])
    assert not out["recorded"]


def test_interview_is_never_recorded_automatically(session):
    app = add(session, "Softacuity", "ME Internship")
    out = sync(session, [mail("reception@softacuity.com", "ME Internship Interview #2 - Alex Rivera", INVITE)])
    assert not out["recorded"] and out["review"][0]["kind"] == "interview"
    session.refresh(app)
    assert app.status == JobStatus.APPLIED and not app.interviewed


def test_settled_and_already_recorded_are_left_alone(session):
    offer = add(session, "RTX", "Mechanical Test Engineer I", status=JobStatus.OFFER)
    done = add(session, "Divergent", "Design Engineer", notes="Rejection email: x 2026-11-01 (message m9)")
    out = sync(session, [
        mail("RTX <careers@rtx.com>", "RTX update", "Mechanical Test Engineer I: we are moving forward with other candidates.", id="m8"),
        mail("Divergent <no-reply@us.greenhouse-mail.io>", "Update from Divergent", "We will not be moving forward.", id="m9"),
    ])
    assert not out["recorded"]
    session.refresh(offer); session.refresh(done)
    assert offer.status == JobStatus.OFFER


def test_seen_messages_are_skipped_and_dry_run_changes_nothing(session):
    app = add(session, "Muon Space", "Mechanical Design Engineer")
    m = mail("Muon Space <no-reply@x.io>", "Update from Muon Space", "We will not be moving forward.")
    assert not sync(session, [m], seen={"m1"})["recorded"]
    out = sync(session, [m], apply=False)
    assert out["recorded"]
    session.refresh(app)
    assert app.status == JobStatus.APPLIED


def test_mail_query_has_the_date():
    assert "after:2026/11/14" in mail_query(datetime(2026, 11, 14))


class FakeMail:
    """Stands in for mailbox.py: `recent(query, limit, body_chars)` returns messages with their text."""

    def __init__(self, messages):
        self.messages = messages
        self.queries = []

    def recent(self, query, limit, body_chars=6000, skip=()):
        self.queries.append(query)
        return [m for m in self.messages if m['id'] not in skip]


def test_outcome_sync_records_once_and_keeps_review(tmp_path, monkeypatch, session):
    import json
    from contextlib import contextmanager
    from jobagent.services import outcome_sync

    @contextmanager
    def fake_session():
        yield session

    monkeypatch.setattr(outcome_sync, "get_db_session", fake_session)
    app = add(session, "Muon Space", "Mechanical Design Engineer")
    add(session, "Anduril", "Mechanical Engineer")
    add(session, "Anduril", "Test Engineer")
    mail = FakeMail([
        {"id": "a1", "date": "2026-11-20T00:00:00+00:00", "from": "Muon <no-reply@x.io>",
                     "subject": "Update from Muon Space", "body": "We will not be moving forward."},
        {"id": "a2", "date": "2026-11-21T00:00:00+00:00", "from": "no-reply@anduril.com",
         "subject": "Your Application to Anduril", "body": "We are moving forward with other candidates."},
    ])
    state = tmp_path / "state.json"
    report = outcome_sync.run_outcome_sync(mail=mail, state_path=state)
    assert [r["job_id"] for r in report["recorded"]] == [app.job_id] and len(report["review"]) == 1
    saved = json.loads(state.read_text())
    assert set(saved["seen"]) == {"a1", "a2"} and saved["review"][0]["message_id"] == "a2"
    again = outcome_sync.run_outcome_sync(mail=mail, state_path=state)
    assert not again["recorded"] and not again["review"]
    assert json.loads(state.read_text())["review"][0]["message_id"] == "a2"
    assert "after:" in mail.queries[0]
