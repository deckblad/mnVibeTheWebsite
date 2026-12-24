from django import forms

from .models import Case, Message

BODY_MAX = Message._meta.get_field("body").max_length


def _body(label="Message"):
    return forms.CharField(label=label, max_length=BODY_MAX, widget=forms.Textarea(attrs={"rows": 6}))


class NewCaseForm(forms.Form):
    """A new case: its type (from ``kinds``), subject and first message. Staff starting one also pick the member
    (``members``, a queryset)."""

    def __init__(self, *args, kinds, members=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.label_suffix = ""
        if members is not None:
            from mnvibe.editing.fields import MemberChoiceField

            self.fields["member"] = MemberChoiceField(members, label="Member")
        self.fields["kind"] = forms.ChoiceField(label="Type", choices=[(k.value, k.label) for k in kinds])
        self.fields["subject"] = forms.CharField(max_length=Case._meta.get_field("subject").max_length)
        self.fields["body"] = _body()


class ReplyForm(forms.Form):
    body = _body("Reply")

    def __init__(self, *args, required=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.label_suffix = ""
        self.fields["body"].required = required


class ApplicationForm(forms.Form):
    """Applying to be a Contributor, which opens an Application case. The submission guidelines are read in the
    form, and accepted to apply."""

    wants_to_post = forms.CharField(
        label="Describe yourself and what you intend to post. Do you represent any business or artist you'd like to "
              "have edit access to?", max_length=BODY_MAX, widget=forms.Textarea(attrs={"rows": 5}))

    def __init__(self, *args, **kwargs):
        from mnvibe.articles.models import Article

        super().__init__(*args, **kwargs)
        self.label_suffix = ""
        self.guidelines_article = Article.guidelines()
        if self.guidelines_article is not None:
            self.fields["guidelines"] = forms.BooleanField(
                label="I've read and accept the submission guidelines",
                error_messages={"required": "Read and accept the submission guidelines."})
