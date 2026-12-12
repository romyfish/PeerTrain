"""Trainee-facing assessment presentation; internal scoring stays unchanged."""

from django import template
import re
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe
from django.utils.translation import get_language, gettext, gettext_noop

register = template.Library()

_STATUSES = {
    1: (gettext_noop("Needs attention"), gettext_noop("Needs improvement"), "attention", "needs-attention"),
    2: (gettext_noop("Finding balance"), gettext_noop("Keep practising"), "balance", "finding-balance"),
    3: (gettext_noop("Making progress"), gettext_noop("Good progress"), "progress", "making-progress"),
    4: (gettext_noop("Well handled"), gettext_noop("Well done"), "handled", "well-handled"),
    5: (gettext_noop("Excellent handling"), gettext_noop("Excellent work"), "excellent", "excellent-handling"),
}


@register.simple_tag
def assessment_status(score, overall=False):
    live_label, overall_label, tone, icon = _STATUSES.get(
        score,
        (gettext_noop("Listening in progress"), gettext_noop("Not enough evidence"), "neutral", "listening-in-progress"),
    )
    return {
        "label": gettext(overall_label if overall else live_label),
        "tone": tone,
        "icon_asset": f"images/boundary-status/{icon}.svg",
    }


@register.filter
def boundary_highlights(value):
    """Highlight dimension names while escaping all model-supplied HTML."""
    parts = re.split(
        r'(\b(?:Agency|Relationship|Safety)(?: Boundary)?\b|主体性(?:边界)?|关系边界|安全边界)',
        str(value), flags=re.I,
    )
    dimensions = {"主体性": "agency", "主体性边界": "agency",
                  "关系边界": "relationship", "安全边界": "safety"}
    return mark_safe(''.join(
        str(format_html('<strong class="boundary-reference-{}">{}</strong>',
                        dimensions.get(part, part.split()[0].lower()), part))
        if index % 2 else str(escape(part)) for index, part in enumerate(parts)
    ))

_FEEDBACK_LABELS = re.compile(
    r"^([ \t]*)(?:\*\*(Boundary tips|边界(?:处理)?提示|Feedback)([：:]?)\*\*|"
    r"(Boundary tips|边界(?:处理)?提示|Feedback)(?=[ \t]*[:：]|[ \t]*$))([ \t]*[:：])?",
    re.IGNORECASE | re.MULTILINE,
)


@register.filter
def localized_feedback_labels(value):
    """Localize headings embedded in saved feedback without changing the record."""
    if get_language() != "zh-hans":
        return value

    def replace(match):
        indent, bold, inside_colon, plain, outside_colon = match.groups()
        label = gettext("Boundary tips") if (bold or plain).lower() != "feedback" else gettext("Feedback")
        return indent + label + ("：" if inside_colon or outside_colon else "")

    return _FEEDBACK_LABELS.sub(replace, str(value))
