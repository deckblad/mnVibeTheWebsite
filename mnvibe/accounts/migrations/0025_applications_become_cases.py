"""Applications to post become cases (mnvibe.cases), so the Application table goes, and the two case emails
are added to Notifications.

Each application is carried over as an Application case first (:func:`carry_over`): the member's answer is its
first message; one still waiting is New (unread for staff); a decided one is Closed with its approval (Approved,
or Declined for a rejection), the reviewer's note as their reply and the decision as an event, read by both sides
(its email went out at the time).
"""

from django.db import migrations, models

#: Old Application.state -> the case's approval.
APPROVALS = {"approved": "approved", "rejected": "declined"}


def carry_over(applications, Case, Message) -> int:
    """Make a case of each of ``applications`` (rows with user, wants_to_post, state, note, created_at,
    reviewed_at, reviewed_by). Returns how many."""
    made = 0
    for application in applications:
        opened = application.created_at
        decided = max(application.reviewed_at, opened) if application.reviewed_at else None  # never before it
        approval = APPROVALS.get(application.state, "")
        closed = bool(approval)
        last = (decided or opened) if closed else opened
        case = Case.objects.create(
            member=application.user, opened_by=application.user, kind="application", subject="Application to post",
            state="closed" if closed else "new", approval=approval,
            decided_by=application.reviewed_by if closed else None, decided_at=decided if closed else None,
            member_wrote_at=opened, member_read_at=last,
            staff_wrote_at=decided if closed else None, staff_read_at=decided if closed else None)
        Case.objects.filter(pk=case.pk).update(created_at=opened, updated_at=last)
        first = Message.objects.create(case=case, author=application.user, body=application.wants_to_post)
        Message.objects.filter(pk=first.pk).update(created_at=opened)
        if closed:
            when = decided or opened
            if application.note.strip():
                note = Message.objects.create(case=case, author=application.reviewed_by, from_staff=True,
                                              body=application.note.strip())
                Message.objects.filter(pk=note.pk).update(created_at=when)
            event = Message.objects.create(
                case=case, author=application.reviewed_by, from_staff=True, event=True,
                body="approved the request" if approval == "approved" else "declined the request")
            Message.objects.filter(pk=event.pk).update(created_at=when)
        made += 1
    return made


def applications_to_cases(apps, schema_editor):
    Application = apps.get_model("accounts", "Application")
    carry_over(Application.objects.select_related("user", "reviewed_by").order_by("created_at", "pk"),
               apps.get_model("cases", "Case"), apps.get_model("cases", "Message"))


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0024_site_health_notifications'),
        ('cases', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(applications_to_cases, migrations.RunPython.noop),
        migrations.AddField(
            model_name='notifications',
            name='case_replies',
            field=models.BooleanField(default=False, verbose_name='Case reply'),
        ),
        migrations.AddField(
            model_name='notifications',
            name='cases',
            field=models.CharField(choices=[('none', 'None'), ('each', 'Live'), ('daily', 'Digest')], default='none', max_length=5, verbose_name='Cases'),
        ),
        migrations.DeleteModel(
            name='Application',
        ),
    ]
