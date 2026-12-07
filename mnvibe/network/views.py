from django.shortcuts import render

from mnvibe.core.permissions import can_add, is_admin

from .models import NetworkLink


def network(request):
    """/network: every link, alphabetically, three across."""
    return render(request, "network/network.html", {
        "links": NetworkLink.objects.all(), "can_add": can_add(request.user, NetworkLink), "can_edit": is_admin(request.user),
    })
