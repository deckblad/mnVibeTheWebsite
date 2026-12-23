"""The case pages.

Everyone works cases from Help -> Cases. Members: /help/cases (their cases), /help/cases/new (also the footer's
"Report a problem" and each page's "Support Case" link, which fill in the type, the page and what it's about) and
/help/cases/<n>.

Staff (Moderators and Admins; the account menu's Cases leads here too) get the same addresses: /help/cases lists the
cases they work (filtered by status and type), /help/cases/new starts one with a member (from Report a problem or
Support Case it opens their own instead) and /help/cases/<n> is where they reply, close, approve and decline.

Users apply to post from Account -> Content's Apply (/account/apply, :func:`apply`), which opens an Application case.
"""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone

from mnvibe.core.pagination import paginate
from mnvibe.core.permissions import can_apply, can_submit, is_admin, moderates

from . import access, actions
from .forms import ApplicationForm, NewCaseForm, ReplyForm
from .models import MODERATOR_KINDS, NEEDS_ITEM, Case, member_unread, staff_unread
from .trusted import hidden_from_member

Kind, State = Case.Kind, Case.State

#: Cases a page.
PER_PAGE = 25


# --- What a case is about --------------------------------------------------
def _item(request):
    """The page named by ?item=<content type>.<id> (the Support Case link), if the member may see it."""
    try:
        type_id, pk = (int(part) for part in request.GET.get("item", "").split("."))
        model = ContentType.objects.get_for_id(type_id).model_class()
    except (ValueError, ContentType.DoesNotExist):
        return None
    if model is None or not hasattr(model, "get_absolute_url"):
        return None
    found = model.objects.visible_to(request.user) if hasattr(model.objects, "visible_to") else model.objects.all()
    return found.filter(pk=pk).first()


def item_param(item) -> str:
    """The ?item= value naming ``item``."""
    return f"{ContentType.objects.get_for_model(item).pk}.{item.pk}"


def _page(request) -> str:
    """The page a site problem is on (?page=), if it's on this site."""
    from mnvibe.core.problems import _clip, _local

    address = request.GET.get("page", "")
    return _clip(_local(request, address)) if address else ""


# --- Members ---------------------------------------------------------------
@login_required
def my_cases(request):
    """Help -> Cases: the member's cases, latest first (staff: the cases they work)."""
    if moderates(request.user):
        return inbox(request)
    page = paginate(request, request.user.cases.exclude(hidden_from_member()).select_related("content_type"),
                    PER_PAGE)
    unread = set(member_unread(request.user).values_list("pk", flat=True))
    for each in page.object_list:
        each.unread = each.pk in unread
    return render(request, "cases/my_cases.html", {"page": page, "help_tab": "cases"})


def _too_many(user) -> bool:
    if moderates(user):
        return False
    return (user.cases.filter(created_at__gte=timezone.now() - timedelta(days=1)).exclude(kind=Kind.TRUSTED).count()
            >= access.DAILY_LIMIT)


@login_required
def new_case(request):
    """A member opens a case. ?type= picks the type, ?item= the page it's about, ?page= the page a site problem
    is on. Staff without ?item= or ?page= start one with a member instead."""
    user = request.user
    if moderates(user) and not (request.GET.get("item") or request.GET.get("page")):
        return staff_new(request)
    if not access.may_open(user):
        raise PermissionDenied
    item = _item(request)
    kinds = access.member_kinds(user, item)
    wanted = request.GET.get("type", "")
    initial = {"kind": wanted if wanted in kinds else kinds[0]}
    page = _page(request)
    if item is not None:
        initial["subject"] = str(item)
    elif page and initial["kind"] == Kind.PROBLEM:
        initial["subject"] = f"Problem on {page}"
    form = NewCaseForm(request.POST if request.method == "POST" else None, kinds=kinds, initial=initial)
    if request.method == "POST" and form.is_valid():
        kind = form.cleaned_data["kind"]
        if kind in NEEDS_ITEM and item is None:
            form.add_error("kind", "Open this from the page you'd like to own.")
        elif _too_many(user):
            form.add_error(None, f"You can open {access.DAILY_LIMIT} cases a day. Please try again tomorrow, "
                                 "or add to one of your open cases.")
        else:
            case = actions.open_case(user, user, kind, form.cleaned_data["subject"], form.cleaned_data["body"],
                                     item=item, page=page if kind == Kind.PROBLEM else "")
            messages.success(request, "Opened your case.")
            return redirect("case", case.pk)
    return render(request, "cases/new_case.html", {"form": form, "item": item, "page": page, "help_tab": "cases",
                                                   "query": request.GET.urlencode()})


def _opened(request, pk):
    """The case ``pk`` as the viewer opens it: (case, True) for one they work as staff, (case, False) for their
    own. 404 otherwise."""
    if moderates(request.user):
        worked = access.staff_cases(request.user).filter(pk=pk).select_related("member", "content_type").first()
        if worked is not None and access.works(request.user, worked):
            return worked, True
    return get_object_or_404(Case.objects.exclude(hidden_from_member()).select_related("content_type"), pk=pk,
                             member=request.user), False


def _inline(request) -> bool:
    """Sent by the case page's script (cases.js), which shows the reply itself: answer with JSON, no redirect."""
    return request.headers.get("X-Case-Inline") == "1"


@login_required
def case(request, pk):
    """One of the member's own cases: read it, reply, close it. Staff get the cases they work as staff."""
    found, staff = _opened(request, pk)
    if staff:
        return staff_case(request, found)
    form = ReplyForm(request.POST if request.method == "POST" and "reply" in request.POST else None)
    if request.method == "POST":
        with transaction.atomic():
            locked = Case.objects.select_for_update().get(pk=found.pk)
            if "close" in request.POST:
                actions.close(locked, request.user)
                messages.success(request, "Closed the case.")
                return redirect("case", pk)
            if form.is_valid():
                actions.reply(locked, request.user, form.cleaned_data["body"])
                if _inline(request):
                    return JsonResponse({"sent": True})
                messages.success(request, "Sent your reply.")
                return redirect("case", pk)
            if _inline(request):
                return JsonResponse({"sent": False}, status=400)
    Case.objects.filter(pk=found.pk).update(member_read_at=timezone.now())
    thread = list(found.messages.select_related("author"))
    return render(request, "cases/case.html", {"case": found, "form": form, "staff": False, "help_tab": "cases",
                                               "thread": thread, "last_id": thread[-1].pk if thread else 0})


@login_required
def case_messages(request, pk):
    """The case page's new messages (?after=<last message id>), for cases.js to add to the thread every few
    seconds, with the case's status now. Marks them read, as opening the page would."""
    found, staff = _opened(request, pk)
    try:
        after = int(request.GET.get("after", "0"))
    except ValueError:
        after = 0
    new = list(found.messages.filter(pk__gt=after).select_related("author"))
    if new:
        Case.objects.filter(pk=found.pk).update(**{"staff_read_at" if staff else "member_read_at": timezone.now()})
    html = render_to_string("cases/messages.html", {"thread": new}, request=request) if new else ""
    return JsonResponse({"html": html, "last": new[-1].pk if new else after, "state": found.get_state_display()})


# --- Applying to post ------------------------------------------------------
def open_application(user):
    return user.cases.filter(kind=Kind.APPLICATION).exclude(state=State.CLOSED).first()


@login_required
def apply(request):
    """Apply to post (Account -> Content's Apply, for Users): opens an Application case. While one is open it
    shows instead."""
    user = request.user
    if not can_apply(user):
        if can_submit(user):
            return redirect("my")
        raise PermissionDenied
    form = ApplicationForm(request.POST if request.method == "POST" else None)
    with transaction.atomic():
        locked = get_user_model().objects.select_for_update().get(pk=user.pk)  # so a double press opens one
        waiting = open_application(locked)
        if waiting is not None:
            return redirect("case", waiting.pk)
        if form.is_valid():
            case = actions.open_case(locked, locked, Kind.APPLICATION, "Application to post",
                                     form.cleaned_data["wants_to_post"])
            if form.cleaned_data.get("guidelines"):
                locked.guidelines_accepted_at = timezone.now()
                locked.save(update_fields=["guidelines_accepted_at"])
            messages.success(request, "Sent your application.")
            return redirect("case", case.pk)
    return render(request, "accounts/apply.html", {"form": form})


# --- Staff -----------------------------------------------------------------
def _check(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not moderates(request.user):
        raise PermissionDenied
    return None


#: The inbox's Status filter: value -> label. "Not closed" (New and Open) is the default.
STATUS_FILTERS = {"": "Not closed", **dict(State.choices), "all": "All"}


def inbox(request):
    if (denied := _check(request)) is not None:
        return denied
    user = request.user
    found = access.staff_cases(user).select_related("member", "content_type")
    show = request.GET.get("status", "")
    show = show if show in STATUS_FILTERS else ""
    if show == "":
        found = found.exclude(state=State.CLOSED)
    elif show != "all":
        found = found.filter(state=show)
    kinds = [(k.value, k.label) for k in Kind if is_admin(user) or k in MODERATOR_KINDS]
    kind = request.GET.get("type", "")
    if kind in Kind.values:
        found = found.filter(kind=kind)
    from mnvibe.editing.fields import MEMBER_LIST, MemberChoiceField, member_options

    members = get_user_model().objects.filter(pk__in=access.staff_cases(user).values("member"))
    sender = request.GET.get("from", "").strip()
    if sender:
        try:
            chosen = MemberChoiceField(members).clean(sender)
        except ValidationError:
            chosen = None
        found = found.filter(member=chosen) if chosen is not None else found.none()
    unread = set(staff_unread().filter(pk__in=found.values("pk")).values_list("pk", flat=True))
    page = paginate(request, found, PER_PAGE)
    for each in page.object_list:
        each.unread = each.pk in unread and each.member_id != user.pk
        each.last = each.messages.filter(event=False).select_related("author").last()
    return render(request, "cases/inbox.html", {
        "help_tab": "cases", "page": page, "statuses": STATUS_FILTERS, "show": show, "kinds": kinds, "kind": kind, "sender": sender,
        "member_list": MEMBER_LIST, "datalists": [(MEMBER_LIST, member_options(members))],
        "filtering": bool(show or kind or sender)})


def staff_new(request):
    """Staff start a case with a member (?member=<username> fills it in, from the members list)."""
    if (denied := _check(request)) is not None:
        return denied
    from mnvibe.editing.fields import MEMBER_LIST, member_label, member_options

    members = get_user_model().objects.filter(is_active=True).exclude(pk=request.user.pk)
    initial = {}
    if chosen := members.filter(username=request.GET.get("member", "")).first():
        initial["member"] = member_label(chosen)
    form = NewCaseForm(request.POST if request.method == "POST" else None, kinds=access.staff_kinds(request.user),
                       members=members, initial=initial)
    if request.method == "POST" and form.is_valid():
        case = actions.open_case(form.cleaned_data["member"], request.user, form.cleaned_data["kind"],
                                 form.cleaned_data["subject"], form.cleaned_data["body"])
        messages.success(request, f"Opened a case with {case.member}.")
        return redirect("case", case.pk)
    return render(request, "cases/staff_new.html", {"form": form, "help_tab": "cases",
                                                    "datalists": [(MEMBER_LIST, member_options(members))]})


def staff_case(request, found):
    """A case staff work (:func:`case` checks that): read, reply, close, approve, decline."""
    pk = found.pk
    deciding = request.POST.get("decision") in ("approve", "decline")
    form = ReplyForm(request.POST if request.method == "POST" and ("reply" in request.POST or deciding) else None,
                     required=not deciding)
    if request.method == "POST":
        with transaction.atomic():
            locked = Case.objects.select_for_update().get(pk=found.pk)
            if "close" in request.POST:
                actions.close(locked, request.user)
                messages.success(request, "Closed the case.")
                return redirect("case", pk)
            if form.is_valid():
                if deciding:
                    if not locked.approvable:
                        raise Http404
                    try:
                        actions.decide(locked, request.user, request.POST["decision"] == "approve",
                                       form.cleaned_data["body"])
                    except actions.CantDecide as reason:
                        messages.error(request, str(reason))
                        return redirect("case", pk)
                    messages.success(request, f"{locked.get_approval_display()}.")
                else:
                    actions.reply(locked, request.user, form.cleaned_data["body"])
                    if _inline(request):
                        return JsonResponse({"sent": True})
                    messages.success(request, "Sent your reply.")
                return redirect("case", pk)
            if _inline(request):
                return JsonResponse({"sent": False}, status=400)
    Case.objects.filter(pk=found.pk).update(staff_read_at=timezone.now())
    thread = list(found.messages.select_related("author"))
    return render(request, "cases/case.html", {
        "case": found, "form": form, "staff": True, "help_tab": "cases", "thread": thread,
        "last_id": thread[-1].pk if thread else 0,
        "earlier": found.member.cases.filter(kind=found.kind).exclude(pk=found.pk)[:10]
        if found.kind == Kind.APPLICATION else None})


# --- Counts ----------------------------------------------------------------
def staff_count(user) -> int:
    """Cases ``user`` works with a member's message no staff member has opened since (one count for all staff)."""
    return staff_unread().filter(pk__in=access.staff_cases(user).exclude(member=user).values("pk")).count()


def member_count(user) -> int:
    """The member's cases with a staff reply they haven't read."""
    return member_unread(user).count()
