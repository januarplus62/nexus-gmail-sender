"""Penyusunan pesan MIME."""
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.policy import SMTP
from html.parser import HTMLParser

from config import settings
from core.errors import ValidationError
from core.validator import Attachment, Recipient, check_header


@dataclass
class Draft:
    sender: str
    to: list[Recipient]
    subject: str
    body: str
    html: bool = False
    cc: list[Recipient] = field(default_factory=list)
    bcc: list[Recipient] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)

    @property
    def recipients(self) -> list[Recipient]:
        return self.to + self.cc + self.bcc

    @property
    def attachment_size(self) -> int:
        return sum(a.size for a in self.attachments)


class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "title"):
            self.hidden += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "title"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(" ".join(data.split()) + (" " if data[-1:].isspace() else ""))


def html_to_text(html: str) -> str:
    p = _TextExtractor()
    p.feed(html)
    p.close()
    lines = [line.strip() for line in "".join(p.parts).splitlines()]
    return "\n".join(line for line in lines if line)


def build(draft: Draft) -> bytes:
    msg = EmailMessage(policy=SMTP)
    msg["From"] = draft.sender
    msg["To"] = ", ".join(map(str, draft.to))
    if draft.cc:
        msg["Cc"] = ", ".join(map(str, draft.cc))
    if draft.bcc:
        msg["Bcc"] = ", ".join(map(str, draft.bcc))   # dihapus Gmail sebelum diteruskan
    msg["Subject"] = check_header(draft.subject, "Subject")
    if draft.html:
        msg.set_content(html_to_text(draft.body) or "(Email ini berformat HTML.)")
        msg.add_alternative(draft.body, subtype="html")
    else:
        msg.set_content(draft.body)
    for a in draft.attachments:
        maintype, subtype = a.mime.split("/")
        msg.add_attachment(a.data, maintype=maintype, subtype=subtype, filename=a.name)
    raw = msg.as_bytes()
    if len(raw) > settings.MAX_ENCODED_MESSAGE:
        raise ValidationError("Email melebihi batas 35 MB setelah di-encode. Kurangi lampiran.")
    return raw
