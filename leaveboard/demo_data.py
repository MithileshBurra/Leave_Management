from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import Category, LeaveDay, LeaveRequest, Role, Staff, Status, Team
from .policy import annual_grants, grant, reviewer_for, working_dates


EXTRA_TEAMS = (
    ("Customer Success", "🤝", "Customer adoption and account relationships", "meera", "Meera", "Kulkarni"),
    ("Quality Assurance", "🔎", "Test planning and release verification", "diego", "Diego", "Martin"),
    ("Data & Analytics", "📊", "Reporting, insight, and experimentation", "aisha", "Aisha", "Khan"),
    ("Marketing", "📣", "Campaigns, brand, and communications", "nolan", "Nolan", "Reed"),
    ("Finance", "💼", "Budgeting, invoicing, and financial operations", "shruti", "Shruti", "Bose"),
    ("IT & Systems", "💻", "Internal tooling and workplace systems", "daniel", "Daniel", "Tan"),
    ("Delivery", "📦", "Project planning and release coordination", "fatima", "Fatima", "Rahman"),
)
FIRST_NAMES = ("Aditi", "Adrian", "Amara", "Bina", "Caleb", "Divya", "Imran", "Jun", "Leah", "Nikhil", "Sara")
LAST_NAMES = ("Bhat", "Chen", "Fernandes", "Gomez", "Gupta", "Jain", "Lim", "Morgan", "Verma", "Wong")
DESIGNATIONS = (
    "Design Specialist", "Software Specialist", "Operations Coordinator", "Account Specialist",
    "Test Specialist", "Data Analyst", "Marketing Associate", "Finance Associate",
    "Systems Specialist", "Delivery Coordinator",
)
ORIGINAL_ACCOUNTS = (
    "maya", "arjun", "nisha", "eli", "kabir", "dev", "anika", "sam",
    "tara", "ria", "yusuf", "neha", "priya", "leena",
)


def demo_password(username):
    return f"LeaveDemo-{username}-26!"


def create_demo_staff(username, first, last, team, role, designation, joined, senior=False, lead=None):
    user_model = get_user_model()
    user, created = user_model.objects.get_or_create(
        username=username, defaults={"first_name": first, "last_name": last, "email": f"{username}@example.test"}
    )
    if not created:
        return Staff.objects.get(user=user), False
    user.set_password(demo_password(username))
    user.save(update_fields=["password"])
    return Staff.objects.create(user=user, sap_id=str(100000 + user.pk), team=team, role=role, designation=designation, joined=joined,
                                senior_specialist=senior, team_lead=lead), True


def sample_request(person, start, status, reason):
    while not working_dates(start, start):
        start += timedelta(days=1)
    grant(person, start.year)
    reviewer = reviewer_for(person)
    leave = LeaveRequest.objects.create(
        staff=person, team=person.team, reviewer=reviewer,
        lead_reviewer=reviewer if person.role == Role.MEMBER else None, category=Category.UNPLANNED,
        start=start, end=start, status=status, reason=reason,
        comment="Coverage confirmed." if status == Status.APPROVED else "",
        decided=timezone.now() if status == Status.APPROVED else None,
    )
    LeaveDay.objects.create(request=leave, date=start)


def expand_demo(today):
    users = get_user_model()
    for user in users.objects.filter(username__in=ORIGINAL_ACCOUNTS, password__startswith="!"):
        user.set_password(demo_password(user.username))
        user.save(update_fields=["password"])

    joined = today.replace(year=today.year - 1, month=1, day=1)
    original_leads = [Staff.objects.select_related("team").get(user__username=username)
                      for username in ("arjun", "kabir", "tara")]
    teams = [lead.team for lead in original_leads]
    leads = [[lead] for lead in original_leads]
    for team_index, username, first, last, designation in (
        (0, "rohan", "Rohan", "Shah", "Experience Team Lead"),
        (1, "irene", "Irene", "Lim", "Platform Team Lead"),
    ):
        lead, created = create_demo_staff(username, first, last, teams[team_index], Role.LEAD,
                                          designation, joined, senior=True)
        leads[team_index].append(lead)
        if created:
            sample_request(lead, today + timedelta(days=12), Status.PENDING, "Personal plans")

    for name, emoji, summary, username, first, last in EXTRA_TEAMS:
        team = Team.objects.filter(staff__user__username=username).first()
        if team is None:
            team, _ = Team.objects.get_or_create(name=name, defaults={"emoji": emoji, "summary": summary})
        teams.append(team)
        lead, created = create_demo_staff(username, first, last, team, Role.LEAD, f"{name} Lead", joined, senior=True)
        leads.append([lead])
        if created:
            sample_request(lead, today + timedelta(days=len(teams) + 8), Status.PENDING, "Family commitments")

    member_number = 0
    for team_index, team in enumerate(teams):
        original_slots = 3 if team_index < 3 else 0
        for slot in range(original_slots, 11):
            member_number += 1
            assigned_lead = leads[team_index][slot % len(leads[team_index])]
            member, created = create_demo_staff(
                f"staff{member_number:03}", FIRST_NAMES[slot], LAST_NAMES[team_index], team, Role.MEMBER,
                DESIGNATIONS[team_index], joined, senior=slot % 5 == 0, lead=assigned_lead,
            )
            if created and slot % 2 == 0:
                sample_request(member, today - timedelta(days=4 + slot + team_index),
                               Status.APPROVED, "Personal appointment")
            if created and slot in (5, 6):
                sample_request(member, today + timedelta(days=slot + 9), Status.PENDING, "Personal plans")

    annual_grants(today.year - 1)
    annual_grants(today.year)
