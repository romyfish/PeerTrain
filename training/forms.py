from django import forms
from django.utils.translation import gettext_lazy as _


class ChatMessageForm(forms.Form):
    content = forms.CharField(
        label=_("Your response"),
        widget=forms.Textarea(
            attrs={
                "rows": 1,
                "placeholder": _("Message the AI help-seeker..."),
                "class": "peertrain-chat-input",
                "autocomplete": "off",
            }
        ),
    )
