from datetime import date, timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from .models import Category, DemoClock, Holiday, LeaveDay, LeaveYear, Notification, Role, Staff, Status


def today():
    return DemoClock.objects.filter(pk=1).values_list("override", flat=True).first() or timezone.localdate()


def allowance(staff):
    return {"annual": 32 if staff.senior_specialist else 28, "restricted": 2}


def grant(staff, year):
    return LeaveYear.objects.get_or_create(staff=staff, year=year, defaults=allowance(staff))[0]


def annual_grants(year):
    eligible = Staff.objects.filter(
        user__is_active=True, role__in=[Role.MEMBER, Role.LEAD], joined__lte=date(year, 12, 31)
    )
    existing = set(LeaveYear.objects.filter(year=year).values_list("staff_id", flat=True))
    LeaveYear.objects.bulk_create([
        LeaveYear(staff=person, year=year, **allowance(person))
        for person in eligible if person.pk not in existing
    ], ignore_conflicts=True)


def working_dates(start, end):
    holidays = set(Holiday.objects.filter(date__range=(start, end)).values_list("date", flat=True))
    dates = (start + timedelta(days=offset) for offset in range((end - start).days + 1))
    return [day for day in dates if day.weekday() < 5 and day not in holidays]


def balances(staff, year, as_of):
    allocation = LeaveYear.objects.filter(staff=staff, year=year).first()
    totals = {key: {"used": 0, "booked": 0, "pending": 0} for key in ("annual", "restricted")}
    days = LeaveDay.objects.filter(
        request__staff=staff, request__status__in=[Status.APPROVED, Status.PENDING],
        date__year=year,
    )
    groups = [
        (days.filter(request__status=Status.APPROVED, date__lte=as_of), "used"),
        (days.filter(request__status=Status.APPROVED, date__gt=as_of), "booked"),
        (days.filter(request__status=Status.PENDING), "pending"),
    ]
    for queryset, key in groups:
        for row in queryset.values("request__category").annotate(total=Count("id")):
            totals[Category(row["request__category"]).pool][key] += row["total"]
    for key, label in (("annual", "Annual leaves"), ("restricted", "Restricted holidays")):
        allocated = getattr(allocation, key, 0)
        counters = totals[key]
        counters.update(label=label, remaining=allocated - sum(counters.values()))
    return totals


def reviewer_for(staff):
    candidates = Staff.objects.filter(user__is_active=True).exclude(pk=staff.pk)
    if staff.role == Role.MEMBER:
        leads = candidates.filter(team=staff.team, role=Role.LEAD)
        assigned = leads.filter(pk=staff.team_lead_id).first() if staff.team_lead_id else None
        return assigned or leads.first()
    return project_manager()


def project_manager():
    return Staff.objects.filter(role=Role.MANAGER, user__is_active=True).order_by("pk").first()


def notify(staff, leave, content):
    Notification.objects.create(staff=staff, text=content, leave=leave)
    transaction.on_commit(lambda: send_mail(
        "Leaveboard update", content, None, [staff.user.email], fail_silently=True
    ), robust=True)
