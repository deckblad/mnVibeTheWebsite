"""The back office's member list: a Created date column, sortable."""

import re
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
    column = re.search(r'href="\?o=([^"&]*)"[^>]*>Created date<', page).group(1).lstrip("-").split(".")[0]
    newest_first = client.get(f"/admin/accounts/user/?o=-{column}").content.decode()
    assert newest_first.index(new.username) < newest_first.index(old.username)
    oldest_first = client.get(f"/admin/accounts/user/?o={column}").content.decode()
    assert oldest_first.index(old.username) < oldest_first.index(new.username)
