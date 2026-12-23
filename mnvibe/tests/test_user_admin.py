"""The back office's member list: a Created date column, sortable."""

from datetime import timedelta

import pytest
from django.utils import timezone

from .helpers import member

pytestmark = pytest.mark.django_db


def test_members_list_has_a_sortable_created_date(client, staff):
    old, new = member("oldtimer"), member("newcomer")
    old.date_joined = timezone.now() - timedelta(days=400)
    old.save(update_fields=["date_joined"])
    client.force_login(staff)
    page = client.get("/admin/accounts/user/").content.decode()
    assert "Created date" in page
    column = page.split("Created date")[0].count('<th scope="col"')  # its place in the header row, from 1
    newest_first = client.get(f"/admin/accounts/user/?o=-{column}").content.decode()
    assert newest_first.index(new.username) < newest_first.index(old.username)
    oldest_first = client.get(f"/admin/accounts/user/?o={column}").content.decode()
    assert oldest_first.index(old.username) < oldest_first.index(new.username)
