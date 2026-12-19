"""WhatsApp message templates for the booking and FAQ replies a small business sends.

Templates are data, not string concatenation: each one names its variables, so a
missing name fails loudly instead of shipping a message with '{name}' in it. Arabic
here is Egyptian colloquial, the register these replies are actually written in.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

LANGUAGES = ("ar", "en")
_PLACEHOLDER = re.compile(r"{(\w+)}")


class TemplateError(Exception):
    """A template was asked for with the wrong variables, or does not exist."""


@dataclass(frozen=True)
class MessageTemplate:
    key: str
    purpose: str
    texts: Mapping[str, str]

    @property
    def variables(self) -> tuple[str, ...]:
        """Every variable any language of this template needs."""
        found: list[str] = []
        for text in self.texts.values():
            for name in _PLACEHOLDER.findall(text):
                if name not in found:
                    found.append(name)
        return tuple(found)

    def render(self, lang: str = "ar", **values: Any) -> str:
        if lang not in self.texts:
            raise TemplateError(
                f"template {self.key!r} has no {lang!r} text; it has {sorted(self.texts)}"
            )
        text = self.texts[lang]
        needed = set(_PLACEHOLDER.findall(text))
        missing = sorted(needed - set(values))
        if missing:
            raise TemplateError(f"template {self.key!r} ({lang}) needs {missing}")
        extra = sorted(set(values) - set(self.variables))
        if extra:
            raise TemplateError(
                f"template {self.key!r} has no variable {extra}; it uses {list(self.variables)}"
            )
        rendered = text.format(**values)
        return re.sub(r"[ \t]{2,}", " ", rendered).strip()


TEMPLATES: dict[str, MessageTemplate] = {
    "booking_confirmed": MessageTemplate(
        key="booking_confirmed",
        purpose="Confirm a booked appointment after the patient picks a slot.",
        texts={
            "ar": "أهلاً {name}، حجزك في {clinic} يوم {date} الساعة {time} اتأكد. "
                  "لو محتاج تغيّره كلمنا على {phone}.",
            "en": "Hi {name}, your appointment at {clinic} on {date} at {time} is confirmed. "
                  "To change it, call {phone}.",
        },
    ),
    "booking_reminder": MessageTemplate(
        key="booking_reminder",
        purpose="Remind the patient the day before and free the slot if they cannot come.",
        texts={
            "ar": "تذكير: {name}، ميعادك بكرة {date} الساعة {time} في {clinic}. "
                  "لو مش هتقدر تيجي، رد علينا بكلمة إلغاء.",
            "en": "Reminder: {name}, your appointment is tomorrow, {date} at {time}, at {clinic}. "
                  "Reply cancel if you cannot make it.",
        },
    ),
    "faq_hours": MessageTemplate(
        key="faq_hours",
        purpose="Answer 'what time do you open' and offer the next step.",
        texts={
            "ar": "{clinic} مفتوح من {open_time} لـ {close_time}، {days}. تحب أحجزلك؟",
            "en": "{clinic} is open from {open_time} to {close_time}, {days}. Would you like me to book you in?",
        },
    ),
    "faq_location": MessageTemplate(
        key="faq_location",
        purpose="Send the address and a map link.",
        texts={
            "ar": "عنواننا: {address}. اللوكيشن على الخريطة: {map_link}",
            "en": "Our address: {address}. Map: {map_link}",
        },
    ),
    "no_reply_follow_up": MessageTemplate(
        key="no_reply_follow_up",
        purpose="One follow-up when a conversation goes quiet, with an easy way out.",
        texts={
            "ar": "أهلاً {name}، لسه مستنيين ردك بخصوص {topic}. "
                  "لو تحب نتكلم في وقت تاني قولي، ومش هزعجك تاني.",
            "en": "Hi {name}, still waiting on your reply about {topic}. "
                  "Tell me a better time and I will follow up then.",
        },
    ),
    "handoff_to_human": MessageTemplate(
        key="handoff_to_human",
        purpose="Hand the chat to a person without leaving the patient waiting.",
        texts={
            "ar": "ثانية واحدة، بحوّلك لـ{person} من الفريق.",
            "en": "One moment, I am passing you to {person} from the team.",
        },
    ),
}


def template_keys() -> list[str]:
    return sorted(TEMPLATES)


def template(key: str) -> MessageTemplate:
    try:
        return TEMPLATES[key]
    except KeyError:
        raise TemplateError(f"no template {key!r}; available: {template_keys()}") from None


def render(key: str, lang: str = "ar", **values: Any) -> str:
    """Render one template. Raises TemplateError for a missing name or a typo."""
    return template(key).render(lang=lang, **values)


def render_all(key: str, **values: Any) -> dict[str, str]:
    """Both languages at once, for a preview before anything is sent."""
    return {lang: template(key).render(lang=lang, **values) for lang in LANGUAGES}
