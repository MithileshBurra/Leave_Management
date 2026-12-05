from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import wraps
from io import BytesIO

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Value
from django.db.models.functions import Concat
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from .forms import LeaveForm, StaffForm, TeamForm, UsernameForm
from .models import Category, DemoClock, LeaveDay, LeaveRequest, LeaveYear, Notification, Role, Staff, Status, Team
from .policy import annual_grants, balances, grant, notify, project_manager, reviewer_for, today, working_dates


def staff_view(*roles):
    def decorate(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            request.staff = get_object_or_404(
                Staff.objects.select_related("user", "team"), user=request.user, user__is_active=True
            )
            if roles and request.staff.role not in roles:
                raise PermissionDenied
            request.as_of = today()
            annual_grants(request.as_of.year)
            return view(request, *args, **kwargs)
        return wrapped
    return decorate


def page(request, template, **context):
    return render(request, template, {
        "actor": request.staff, "as_of": request.as_of,
        "unread": request.staff.notifications.filter(read=False).count(), **context,
    })


def leave_records():
    return LeaveRequest.objects.select_related("staff__user", "team", "reviewer__user",
                                               "lead_reviewer__user").prefetch_related("days")


def years_for(staff):
    return list(staff.leave_years.order_by("-year").values_list("year", flat=True))


def year_from(request, years):
    raw = request.GET.get("year", "")
    if raw.isascii() and raw.isdecimal() and len(raw) == 4 and int(raw) in years:
        return int(raw)
    return request.as_of.year


def parse_date(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def team_overview():
    teams = Team.objects.order_by("name")
    leads = defaultdict(list)
    for lead in Staff.objects.select_related("user").filter(
        role=Role.LEAD, user__is_active=True
    ).order_by("pk"):
        leads[lead.team_id].append(lead)
    counts = dict(Staff.objects.filter(role=Role.MEMBER, user__is_active=True).values("team_id")
                  .annotate(total=Count("id")).values_list("team_id", "total"))
    return [{"team": team, "leads": leads[team.pk], "total": counts.get(team.pk, 0)} for team in teams]


@require_http_methods(["GET", "POST"])
def home(request):
    if request.user.is_authenticated:
        return dashboard(request)
    form = AuthenticationForm(request, data=request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        return redirect("home")
    return render(request, "welcome.html", {"form": form})


@require_POST
def sign_out(request):
    logout(request)
    return redirect("home")


@staff_view()
@require_http_methods(["GET", "POST"])
def account(request):
    username_data = password_data = None
    action = request.POST.get("action")
    if action == "username":
        username_data = request.POST
    elif action == "password":
        password_data = request.POST
    username_form = UsernameForm(request.user, username_data)
    password_form = PasswordChangeForm(request.user, password_data)
    if username_form.is_bound and username_form.is_valid():
        try:
            with transaction.atomic():
                request.user.username = username_form.cleaned_data["username"]
                request.user.save(update_fields=["username"])
        except IntegrityError:
            username_form.add_error("username", "This username is already in use.")
        else:
            messages.success(request, "Username updated.")
            return redirect("account")
    if password_form.is_bound and password_form.is_valid():
        user = password_form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Password updated.")
        return redirect("account")
    return page(request, "account.html", username_form=username_form, password_form=password_form, nav="account")


@staff_view()
def dashboard(request):
    staff = request.staff
    if staff.role == Role.HR:
        return redirect("reports")
    if staff.role == Role.MANAGER:
        teams = team_overview()
        queue = leave_records().filter(reviewer=staff, status=Status.PENDING)
        return page(request, "manager.html", nav="teams", teams=teams, queue=queue[:5],
                    pending=queue.count(), people=sum(row["total"] for row in teams),
                    lead_count=sum(len(row["leads"]) for row in teams))
    return personal(request, staff, own=True)


def personal(request, staff, own=False):
    years = years_for(staff)
    year = year_from(request, years)
    leaves = leave_records().filter(staff=staff, days__date__year=year).distinct()
    balance_rows = balances(staff, year, request.as_of)
    latest = leave_records().filter(staff=staff)
    current = latest.filter(status=Status.APPROVED, days__date=request.as_of).distinct()
    upcoming = latest.filter(days__date__gt=request.as_of,
                             status__in=[Status.APPROVED, Status.PENDING]).distinct().order_by("start")
    year_approved = LeaveDay.objects.filter(request__status=Status.APPROVED,
                                           request__staff=staff, date__year=year)
    monthly = Counter(day.month for day in year_approved.values_list("date", flat=True))
    chart = [{"month": date(year, month, 1).strftime("%b"),
              "days": monthly[month]} for month in range(1, 13)]
    peak = max(max(monthly.values(), default=1), 5)
    for item in chart:
        item["height"] = item["days"] / peak * 100
        item["current"] = request.as_of.strftime("%b") == item["month"]
    pending_reviews = staff.reviews.filter(status=Status.PENDING).count() if staff.role == Role.LEAD else 0
    return page(request, "personal.html", nav="home", person=staff, own=own, year=year, years=years,
                balance_rows=balance_rows, leave_rows=leaves, current=current, upcoming=upcoming,
                reviewer=reviewer_for(staff), chart=chart, pending_reviews=pending_reviews)


@staff_view(Role.MEMBER, Role.LEAD)
def apply(request):
    staff = request.staff
    tomorrow = request.as_of + timedelta(days=1)
    default_date = working_dates(tomorrow, tomorrow + timedelta(days=7))[0]
    initial = {"start": default_date, "end": default_date}
    form = LeaveForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            staff = Staff.objects.select_for_update().get(pk=staff.pk)
            data = form.cleaned_data
            reviewer = reviewer_for(staff)
            dates = working_dates(data["start"], data["end"])
            category = Category(data["category"])
            if not reviewer or not staff.team_id:
                form.add_error(None, "Ask the Project Manager to assign a reviewer.")
            elif data["start"] < max(request.as_of, staff.joined):
                form.add_error("start", "Choose a date from today onward.")
            elif data["end"].year > request.as_of.year + 1:
                form.add_error("end", "Choose dates in this leave year or next year.")
            elif not dates:
                form.add_error("end", "This range contains no scheduled working days.")
            elif LeaveDay.objects.filter(
                request__staff=staff, request__status__in=[Status.PENDING, Status.APPROVED], date__in=dates
            ).exists():
                form.add_error("start", "A pending or approved request already covers one of these dates.")
            else:
                for year, count in Counter(day.year for day in dates).items():
                    grant(staff, year)
                    pool = balances(staff, year, request.as_of)[category.pool]
                    remaining = pool["remaining"]
                    if remaining < count:
                        form.add_error("category", f"Only {max(0, remaining)} {pool['label'].lower()} days are available for {year}.")
                if not form.errors:
                    leave = LeaveRequest.objects.create(
                        staff=staff, reviewer=reviewer, team=staff.team, category=category,
                        lead_reviewer=reviewer if staff.role == Role.MEMBER else None,
                        start=data["start"], end=data["end"], reason=data["reason"],
                        attachment=data["attachment"] or "",
                    )
                    LeaveDay.objects.bulk_create([LeaveDay(request=leave, date=day) for day in dates])
                    notify(reviewer, leave, f"{staff.display_name} submitted a {leave.get_category_display().lower()} leave request.")
                    messages.success(request, f"Request sent to {reviewer.display_name}.")
                    return redirect("detail", pk=leave.pk)
    return page(request, "apply.html", nav="apply", form=form, reviewer=reviewer_for(staff),
                balance_rows=balances(staff, request.as_of.year, request.as_of))


@require_GET
@staff_view(Role.MEMBER, Role.LEAD)
def leave_preview(request):
    start, end = (parse_date(request.GET.get(key)) for key in ("start", "end"))
    if not start or not end or not 0 <= (end - start).days < 366:
        return JsonResponse({"days": None})
    return JsonResponse({"days": len(working_dates(start, end))})


def filtered_requests(request):
    staff = request.staff
    records = leave_records()
    scope = request.GET.get("scope", "review" if staff.role in (Role.LEAD, Role.MANAGER) else "mine")
    if staff.role == Role.MEMBER or (staff.role == Role.LEAD and scope == "mine"):
        records = records.filter(staff=staff)
    elif staff.role == Role.LEAD:
        records = records.filter(team=staff.team)
        if scope == "forwarded":
            records = records.filter(lead_reviewer=staff, lead_approved__isnull=False)
    elif staff.role == Role.MANAGER and scope == "review":
        records = records.filter(reviewer=staff)
    selected_team = request.GET.get("team", "")
    selected_person = request.GET.get("person", "")
    if staff.role in (Role.MANAGER, Role.HR) and selected_team.isascii() and selected_team.isdecimal() and len(selected_team) < 10:
        records = records.filter(team_id=int(selected_team))
    if staff.role == Role.MANAGER and selected_person.isascii() and selected_person.isdecimal() and len(selected_person) < 10:
        records = records.filter(staff_id=int(selected_person))
    status, category, name = [request.GET.get(key, "").strip() for key in ("status", "category", "name")]
    if status in Status.values:
        records = records.filter(status=status)
    if category in Category.values:
        records = records.filter(category=category)
    if name:
        records = records.annotate(full_name=full_name()).filter(
            Q(full_name__icontains=name[:120]) | Q(staff__sap_id__icontains=name[:20])
        )
    start, end = parse_date(request.GET.get("from")), parse_date(request.GET.get("to"))
    if start:
        records = records.filter(end__gte=start)
    if end:
        records = records.filter(start__lte=end)
    year = request.GET.get("year", "")
    if year.isascii() and year.isdecimal() and len(year) == 4 and 1900 <= int(year) <= 9998:
        records = records.filter(days__date__year=int(year)).distinct()
    return records


def full_name():
    return Concat("staff__user__first_name", Value(" "), "staff__user__last_name")


@staff_view()
def requests(request):
    if request.staff.role == Role.HR:
        return redirect("reports")
    scope = request.GET.get("scope", "review" if request.staff.role in (Role.LEAD, Role.MANAGER) else "mine")
    own = request.staff.role == Role.MEMBER or (request.staff.role == Role.LEAD and scope == "mine")
    return page(request, "requests.html", nav="review" if not own else "history", own=own, scope=scope,
                leave_rows=filtered_requests(request), statuses=Status.choices, categories=Category.choices,
                query=request.GET.urlencode(), teams=Team.objects.order_by("name"))


def accessible_leave(request, pk, *, lock=False):
    records = leave_records()
    if lock:
        records = records.select_for_update(of=("self",))
    leave = get_object_or_404(records, pk=pk)
    staff = request.staff
    if (staff.pk == leave.staff_id or staff.role == Role.MANAGER or
            (staff.role == Role.LEAD and staff.team_id == leave.team_id)):
        return leave
    raise PermissionDenied


@staff_view(Role.MEMBER, Role.LEAD, Role.MANAGER)
def detail(request, pk):
    staff = request.staff
    if request.method == "POST":
        with transaction.atomic():
            leave = accessible_leave(request, pk, lock=True)
            if not leave.is_pending:
                messages.info(request, "This request has already been resolved.")
                return redirect("detail", pk=pk)
            action = request.POST.get("action")
            if action == "withdraw":
                if leave.staff_id != staff.pk:
                    raise PermissionDenied
                status = Status.WITHDRAWN
            else:
                if leave.reviewer_id != staff.pk or leave.staff_id == staff.pk or staff.role not in (Role.LEAD, Role.MANAGER):
                    raise PermissionDenied
                if action not in (Status.APPROVED, Status.REJECTED):
                    raise PermissionDenied
                status = action
            comment = request.POST.get("comment", "").strip()[:500]
            if status == Status.APPROVED and staff.role == Role.LEAD:
                manager = project_manager()
                if manager is None:
                    messages.error(request, "No active Project Manager can receive this request.")
                    return redirect("detail", pk=pk)
                leave.lead_reviewer = staff
                leave.lead_comment = comment
                leave.lead_approved = timezone.now()
                leave.reviewer = manager
                leave.save(update_fields=["lead_reviewer", "lead_comment", "lead_approved", "reviewer"])
                notify(manager, leave, f"{leave.staff.display_name}’s request was forwarded for your approval.")
                notify(leave.staff, leave, "Your Team Lead approved the request. It is now pending with the Project Manager.")
                messages.success(request, "Team Lead approval recorded. Request forwarded to the Project Manager.")
                return redirect("detail", pk=pk)
            leave.status = status
            leave.comment = comment
            leave.decided = timezone.now()
            leave.save(update_fields=["status", "comment", "decided"])
            recipient = leave.reviewer if status == Status.WITHDRAWN else leave.staff
            update = f"{leave.staff.display_name}’s {leave.get_category_display().lower()} leave request was {status}."
            notify(recipient, leave, update)
            if leave.lead_approved and leave.lead_reviewer_id != recipient.pk:
                notify(leave.lead_reviewer, leave, update)
            messages.success(request, f"Request {status}.")
        return redirect("detail", pk=pk)
    leave = accessible_leave(request, pk)
    return page(request, "detail.html", nav="history" if leave.staff_id == staff.pk else "review",
                leave=leave, can_decide=leave.is_pending and leave.reviewer_id == staff.pk,
                can_withdraw=leave.is_pending and leave.staff_id == staff.pk)


@require_GET
@staff_view(Role.MEMBER, Role.LEAD, Role.MANAGER)
def attachment(request, pk):
    leave = accessible_leave(request, pk)
    if not leave.attachment:
        raise Http404
    try:
        file = leave.attachment.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    return FileResponse(file, as_attachment=True)


@staff_view()
def notifications(request):
    items = request.staff.notifications.select_related("leave__staff__user").order_by("-created", "-pk")
    if request.method == "POST":
        items.filter(read=False).update(read=True)
        return redirect("notifications")
    return page(request, "notifications.html", nav="notifications", items=items)


@require_GET
@staff_view()
def notification_count(request):
    count = Notification.objects.filter(staff=request.staff, read=False).count()
    return JsonResponse({"unread": count})


@staff_view(Role.MANAGER)
def team_detail(request, pk):
    team = get_object_or_404(Team, pk=pk)
    roster = list(Staff.objects.filter(team=team).select_related("user"))
    roster.sort(key=lambda person: (not person.user.is_active, person.role != Role.LEAD, person.name))
    return page(request, "team.html", nav="teams", team=team, roster=roster,
                leads=[person for person in roster if person.role == Role.LEAD and person.user.is_active])


@staff_view(Role.MANAGER)
def edit_team(request, pk):
    team = get_object_or_404(Team, pk=pk)
    form = TeamForm(request.POST or None, instance=team)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Team details updated.")
        return redirect("team", pk=pk)
    return page(request, "edit.html", nav="teams", title="Edit team", team=team, form=form)


@staff_view(Role.MANAGER)
def profile(request, pk):
    staff = get_object_or_404(Staff.objects.select_related("team", "user"), pk=pk, role__in=[Role.LEAD, Role.MEMBER])
    return personal(request, staff)


@staff_view(Role.MANAGER)
def add_staff(request, pk):
    team = get_object_or_404(Team, pk=pk)
    return staff_editor(request, team)


@staff_view(Role.MANAGER)
def edit_staff(request, pk):
    person = get_object_or_404(Staff.objects.select_related("team", "user"), pk=pk, role__in=[Role.LEAD, Role.MEMBER])
    return staff_editor(request, person.team, person)


def staff_editor(request, team, person=None):
    initial = {"first_name": person.user.first_name, "last_name": person.user.last_name,
               "email": person.user.email} if person else {}
    form = StaffForm(request.POST or None, team=team, instance=person, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            staff = form.save(commit=False)
            names = {key: form.cleaned_data[key] for key in ("first_name", "last_name", "email")}
            if person:
                staff.user.first_name = names["first_name"]
                staff.user.last_name = names["last_name"]
                staff.user.email = names["email"]
                user_fields = ["first_name", "last_name", "email"]
                if form.cleaned_data["password"]:
                    staff.user.set_password(form.cleaned_data["password"])
                    user_fields.append("password")
                staff.user.save(update_fields=user_fields)
            else:
                users = get_user_model().objects
                base = slugify(f"{names['first_name']}.{names['last_name']}")[:80] or "member"
                candidate = base
                index = 2
                while users.filter(username=candidate).exists():
                    candidate = f"{base}-{index}"
                    index += 1
                staff.user = users.create_user(username=candidate, password=form.cleaned_data["password"], **names)
                staff.team = team
                staff.role = Role.MEMBER
                staff.joined = request.as_of
            staff.save()
            if not person:
                grant(staff, request.as_of.year)
        messages.success(request, "Member details saved." if person else "Team member added with a full current-year allocation.")
        return redirect("profile", pk=staff.pk)
    return page(request, "edit.html", nav="teams", title="Edit member" if person else "Add team member",
                team=team, form=form, person=person)


@require_POST
@staff_view(Role.MANAGER)
def staff_access(request, pk):
    with transaction.atomic():
        person = get_object_or_404(Staff.objects.select_related("user"), pk=pk, role__in=[Role.LEAD, Role.MEMBER])
        enable = request.POST.get("active") == "yes"
        if person.user.is_active == enable:
            return redirect("profile", pk=pk)
        if not enable and person.reviews.filter(status=Status.PENDING).exists():
            messages.error(request, "Resolve the member’s pending reviews before deactivating access.")
            return redirect("profile", pk=pk)
        person.user.is_active = enable
        person.user.save(update_fields=["is_active"])
        if enable:
            grant(person, request.as_of.year)
    messages.success(request, "Access restored." if enable else "Access deactivated. Leave history is retained.")
    return redirect("profile", pk=pk)


def report_data(request):
    years = list(LeaveYear.objects.order_by("-year").values_list("year", flat=True).distinct())
    year = year_from(request, years)
    value = request.GET.get("month", "")
    month = int(value) if value in {str(number) for number in range(1, 13)} else 0
    team = selected_export_object(Team.objects.all(), request.GET.get("team", ""))
    people = Staff.objects.filter(role__in=[Role.MEMBER, Role.LEAD], joined__year__lte=year)
    if team:
        people = people.filter(team=team)
    people = people.select_related("user", "team").order_by("team__name", "user__first_name", "user__last_name")
    days = LeaveDay.objects.filter(date__year=year, request__staff__in=people,
                                  request__status=Status.APPROVED, date__lte=request.as_of)
    if month:
        days = days.filter(date__month=month)
    stats = {(row["request__staff_id"], row["request__category"]): row["total"]
             for row in days.values("request__staff_id", "request__category").annotate(total=Count("id"))}
    rows = []
    groups = Counter()
    for person in people:
        used = [stats.get((person.pk, category), 0) for category in Category.values]
        rows.append({"staff": person, "used": used, "total": sum(used)})
        groups[person.team.name] += sum(used)
    return {"year": year, "years": years, "month": month, "rows": rows, "teams": Team.objects.order_by("name"),
            "selected_team": team, "categories": Category.labels,
            "months": [(number, date(year, number, 1).strftime("%B")) for number in range(1, 13)],
            "approved_days": sum(groups.values()), "groups": groups.items()}


@staff_view(Role.MANAGER, Role.HR)
def reports(request):
    return page(request, "reports.html", nav="reports", **report_data(request))


def write_workbook(headers, rows, name):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Leave records"
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="171B36")
    for values in rows:
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for column in sheet.columns:
        width = max(len(str(cell.value or "")) for cell in column)
        sheet.column_dimensions[column[0].column_letter].width = min(max(width + 4, 13), 50)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return FileResponse(output, as_attachment=True, filename=f"{name}.xlsx")


def selected_export_object(records, value):
    if value.isascii() and value.isdecimal() and len(value) < 10:
        return records.filter(pk=int(value)).first()
    return None


def request_export_subject(request):
    staff = request.staff
    if staff.role == Role.MEMBER or (staff.role == Role.LEAD and request.GET.get("scope") == "mine"):
        return staff.name
    if staff.role == Role.LEAD:
        return staff.team.name
    person = selected_export_object(
        Staff.objects.select_related("user").filter(role__in=[Role.MEMBER, Role.LEAD]),
        request.GET.get("person", ""),
    )
    if person:
        return person.name
    team = selected_export_object(Team.objects.all(), request.GET.get("team", ""))
    return team.name if team else "Overall"


@require_GET
@staff_view()
def export(request):
    if request.staff.role == Role.HR or request.GET.get("kind") == "report":
        if request.staff.role not in (Role.HR, Role.MANAGER):
            raise PermissionDenied
        data = report_data(request)
        headers = ["Name", "SAP ID", "Team", "Designation", *Category.labels, "Approved days"]
        rows = [[row["staff"].name, row["staff"].sap_id, row["staff"].team.name, row["staff"].designation,
                 *row["used"], row["total"]]
                for row in data["rows"]]
        subject = data["selected_team"].name if data["selected_team"] else "Overall"
        title = f"{subject} Leave Utilization"
    else:
        records = filtered_requests(request)
        headers = ["Name", "SAP ID", "Team", "Leave type", "Start", "End", "Working days",
                   "Status", "Reviewer", "Reviewer SAP ID"]
        rows = [[leave.staff.name, leave.staff.sap_id, leave.team.name, leave.get_category_display(), leave.start,
                 leave.end, leave.day_count, leave.approval_status, leave.reviewer.name, leave.reviewer.sap_id]
                for leave in records]
        title = f"{request_export_subject(request)} Leave Requests"
    if request.GET.get("format") == "print":
        return page(request, "print.html", headers=headers, rows=rows, report_title=title)
    return write_workbook(headers, rows, slugify(title, allow_unicode=True))


@require_POST
@staff_view(Role.MANAGER)
def demo_clock(request):
    with transaction.atomic():
        if request.POST.get("action") == "today":
            DemoClock.objects.update_or_create(pk=1, defaults={"override": None})
            messages.success(request, "The demo date is back to today.")
        else:
            target = date(timezone.localdate().year + 1, 1, 1)
            DemoClock.objects.update_or_create(pk=1, defaults={"override": target})
            annual_grants(target.year)
            messages.success(request, f"January 1 rollover applied for {target.year}. Prior years are available in member profiles.")
    return redirect("home")
