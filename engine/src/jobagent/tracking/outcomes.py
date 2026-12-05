"""Record employer replies to applications already sent: rejections, and interview invitations.

The queue knows an application went out, but not what came back. Without this, a rejected
application sits as APPLIED for weeks and every outcome figure on the dashboard is stale.
The employer's own email is the record, so this reads replies and settles them.

Rejections are recorded automatically only when the email is unmistakably a rejection and
names exactly one application: either the email states the posting's title, or he has only
ever applied to that employer once. Everything else (two applications at one employer and no
title, an interview invitation) is listed for him to confirm, because recording the wrong
outcome hides a live application or invents one. Interview invitations are never recorded
automatically: a receipt that says "if you are a match we will schedule an interview" reads
much like one.

This module never reads a mailbox. The caller supplies already-fetched messages.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Dict, Iterable, List, Optional

from ..db.models import Application, Job, JobStatus
from .email_reconcile import _conflicts, _norm

_REJECT = [re.compile(p, re.I) for p in (
    r"\b(?:not|won'?t|will not|unable to|cannot)\s+(?:to\s+)?(?:be\s+)?(?:moving|move|proceed(?:ing)?|advanc(?:e|ing))\s+(?:forward|further|you forward)",
    r"\b(?:moving|move|proceed(?:ing)?|go(?:ing)?)\s+(?:forward\s+)?with\s+(?:other|another|a different|different)\s+(?:candidate|applicant)",
    r"\bpursu(?:e|ing)\s+(?:other|another)\s+(?:candidate|applicant)",
    r"\bother\s+(?:candidates|applicants)\s+(?:whose|who)\s+(?:skills|experience|qualifications|background|more closely)",
    r"\b(?:have|has|were|was)\s+not\s+(?:been\s+)?selected\b",
    r"\b(?:position|role|requisition|opening)\s+has\s+(?:now\s+)?been\s+(?:filled|closed|cancel+ed)",
    r"\bno\s+longer\s+(?:being\s+)?(?:considered|under consideration|in consideration)",
    r"\bregret\s+to\s+(?:inform|let you know|tell you)",
    r"\b(?:not|isn'?t)\s+(?:a|the)\s+(?:right|best|strong)\s+(?:fit|match)",
    r"\bnot\s+(?:be\s+)?able\s+to\s+offer\s+you",
)]

_INTERVIEW = [re.compile(p, re.I) for p in (
    r"\b(?:like|love|want|pleased|happy|excited)\s+to\s+(?:invite\s+you|schedule|set\s+up|move\s+you\s+forward|move\s+forward\s+with\s+you)",
    r"\binvit(?:e|ing)\s+you\s+to\s+(?:an?\s+|the\s+)?(?:\w+\s+){0,2}(?:interview|call|screen|onsite|conversation)",
    r"\binterview\s+(?:invitation|request|confirmation|reminder|scheduled)",
    r"\b(?:schedule|book|pick)\s+(?:a|an|your)\s+(?:time|slot|\w+\s+){0,2}(?:interview|phone\s+screen|call)",
    r"\bavailability\s+for\s+(?:a|an)\s+(?:\w+\s+){0,2}(?:interview|call|screen|conversation)",
    r"\binterview\b[^.\n]{0,40}\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
)]
_INTERVIEW_SUBJECT = re.compile(r"\binterview\b", re.I)

# "If your background matches, a recruiter will reach out to schedule an interview" is a receipt.
_CONDITIONAL = re.compile(r"\b(?:if|should|once|when)\b[^.!?\n]{0,120}$", re.I)

_WS = re.compile(r"\s+")


@dataclass
class Reply:
    message_id: str
    received_at: Optional[datetime]
    sender: str
    subject: str
    body: str

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Reply":
        when = d.get("date") or d.get("received_at") or d.get("receivedAt")
        parsed = None
        if isinstance(when, datetime):
            parsed = when
        elif when:
            try:
                parsed = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
            except ValueError:
                parsed = None
        if parsed is not None and parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return cls(message_id=str(d.get("id") or d.get("message_id") or ""), received_at=parsed,
                   sender=str(d.get("from") or d.get("sender") or ""), subject=str(d.get("subject") or ""),
                   body=str(d.get("body") or d.get("snippet") or ""))


def classify(subject: str, body: str) -> Optional[str]:
    """'rejected', 'interview' or None. A rejection wins: "after your interview, we decided to
    move forward with other candidates" is a rejection. A phrase inside a condition ("if this
    role isn't the right fit", "if you are a match we will schedule an interview") states nothing."""
    text = _WS.sub(" ", f"{subject}. {body[:8000]}")

    def stated(patterns):
        return any(not _CONDITIONAL.search(text[max(0, m.start() - 140):m.start()])
                   for p in patterns for m in p.finditer(text))

    if stated(_REJECT):
        return "rejected"
    if stated(_INTERVIEW) or _INTERVIEW_SUBJECT.search(subject):
        return "interview"
    return None


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _sender_parts(sender: str) -> str:
    """Display name plus the mailbox and domain labels, minus the generic ones."""
    m = re.match(r'\s*"?([^"<]*?)"?\s*<([^>]+)>', sender)
    name, address = (m.group(1), m.group(2)) if m else ("", sender)
    local, _, domain = address.partition("@")
    generic = {"no", "reply", "noreply", "donotreply", "do", "not", "careers", "career", "jobs", "job", "recruiting",
               "recruiter", "talent", "hr", "mail", "email", "us", "com", "io", "net", "org", "notifications",
               "myworkday", "greenhouse", "lever", "ashbyhq", "icims", "smartrecruiters", "workday", "hire"}
    labels = [w for w in re.split(r"[^a-z0-9]+", f"{local} {domain}".lower()) if w and w not in generic]
    return f"{name} {' '.join(labels)}"


def names_company(reply: Reply, company: str) -> bool:
    """The employer is named in the sender or the subject (never only the body: a one-word
    employer such as ALSO or Vast turns up in any message's prose)."""
    target = _squash(_norm(company)) or _squash(company)
    if len(target) < 3:
        return False
    header = f"{_sender_parts(reply.sender)} {reply.subject}"
    norm_header = f" {_norm(header)} "
    if f" {_norm(company)} " in norm_header:
        return True
    return len(target) >= 5 and target in _squash(header)


def names_title(reply: Reply, job: Job) -> bool:
    text = f" {_norm(reply.subject + ' ' + reply.body[:8000])} "
    title = _norm(re.sub(r"\([^)]*\)", " ", job.title or ""))
    if job.external_req_id and len(str(job.external_req_id)) >= 4 and re.search(rf"\b{re.escape(str(job.external_req_id))}\b", reply.subject + " " + reply.body):
        return True
    if len(title) < 8 or f" {title} " not in text:
        return False
    # The title in the email may be a longer sibling ("Mechanical Engineer II"); the level must agree.
    window = text[text.index(f" {title} "):][: len(title) + 40]
    return not _conflicts(window, job.title or "")


def _applied_at(app: Application) -> Optional[datetime]:
    when = app.applied_date
    if when is not None and when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def match_reply(reply: Reply, applications: List[Application]):
    """(application, how) for the one application this reply settles, or (None, reason)."""
    at_company = [a for a in applications if a.job is not None and names_company(reply, a.job.company_name)]
    if reply.received_at is not None:
        at_company = [a for a in at_company if (_applied_at(a) is None or _applied_at(a) <= reply.received_at)]
    if not at_company:
        return None, "no application at this employer"
    titled = [a for a in at_company if names_title(reply, a.job)]
    if len(titled) == 1:
        return titled[0], "title"
    if len(titled) > 1:
        return None, "several applications match the title"
    if len(at_company) == 1:
        return at_company[0], "only application at this employer"
    return None, f"{len(at_company)} applications at this employer and the email names none"


_SETTLED = {JobStatus.OFFER, JobStatus.WITHDRAWN, JobStatus.REJECTED}


def sync(session, messages: Iterable[Dict[str, Any]], apply: bool = True, seen: Optional[set] = None) -> Dict[str, Any]:
    """Classify replies, record clear rejections, and return everything else for review."""
    seen = seen if seen is not None else set()
    applications = session.query(Application).join(Job, Application.job_id == Job.id).all()
    recorded, review, unmatched, handled = [], [], [], []
    for raw in messages:
        reply = Reply.from_dict(raw)
        if reply.message_id and reply.message_id in seen:
            continue
        kind = classify(reply.subject, reply.body)
        if kind is None:
            continue
        handled.append(reply.message_id)
        app, how = match_reply(reply, applications)
        when = reply.received_at.date().isoformat() if reply.received_at else "date unknown"
        item = {"kind": kind, "message_id": reply.message_id, "date": when, "sender": reply.sender,
                "subject": reply.subject}
        if app is None:
            (unmatched if how == "no application at this employer" else review).append({**item, "reason": how})
            continue
        item.update(job_id=app.job_id, company=app.job.company_name, title=app.job.title,
                    was=app.status.value if app.status else None, matched_by=how)
        if reply.message_id and reply.message_id in (app.notes or ""):
            continue
        if kind == "interview":
            if app.status in (JobStatus.INTERVIEW, JobStatus.OFFER) or app.interviewed:
                continue
            review.append({**item, "reason": "interview invitations are confirmed by hand"})
            continue
        if app.status in _SETTLED:
            continue
        recorded.append(item)
        if apply:
            note = f"Rejection email: {reply.sender} {when} (message {reply.message_id})"
            app.status = JobStatus.REJECTED
            app.notes = f"{app.notes}\n{note}".strip() if app.notes else note
            app.job.status = JobStatus.REJECTED
    if apply:
        session.commit()
    return {"recorded": recorded, "review": review, "unmatched": unmatched, "handled": handled}


def mail_query(since: datetime) -> str:
    """Gmail search for replies worth classifying; classify() makes the decision."""
    terms = ('"move forward" OR "moving forward" OR "other candidates" OR "not selected" OR "regret to" '
             'OR "been filled" OR "no longer" OR "unfortunately" OR interview OR "next steps" OR "schedule"')
    return f"after:{since:%Y/%m/%d} -in:sent -category:promotions -category:social ({terms})"
