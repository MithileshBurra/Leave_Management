from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from leaveboard.demo_data import expand_demo
from leaveboard.models import Category, DemoClock, Holiday, LeaveDay, LeaveRequest, Role, Staff, Status, Team
from leaveboard.policy import annual_grants, grant, reviewer_for, working_dates


class Command(BaseCommand):
    help = "Load fictional employees and requests into an empty demo database."

    def add_arguments(self, parser):
        parser.add_argument("--upgrade", action="store_true", help="Extend the previous demo while keeping its records.")

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        if Staff.objects.exists():
            if not options["upgrade"]:
                raise CommandError("This demo already has data. Use --upgrade or start with a new LEAVEBOARD_DATA directory.")
            expand_demo(today)
            self.stdout.write(self.style.SUCCESS("Expanded the demo while keeping existing records."))
            return
        joined = today.replace(year=today.year - 1, month=1, day=1)
        definitions = [
            ("Product Design", "🎨", "Design systems and product experience"),
            ("Engineering", "🛠️", "Platform and application development"),
            ("Operations", "🧭", "Planning, delivery, and team support"),
        ]
        design, engineering, operations = [Team.objects.create(name=name, emoji=emoji, summary=summary)
                                           for name, emoji, summary in definitions]
        specs = [
            ("maya", "Maya", "Sharma", design, Role.MEMBER, "Product Designer", False),
            ("arjun", "Arjun", "Rao", design, Role.LEAD, "Design Lead", True),
            ("nisha", "Nisha", "Mehta", design, Role.MEMBER, "UX Researcher", False),
            ("eli", "Eli", "D'Souza", design, Role.MEMBER, "Visual Designer", False),
            ("kabir", "Kabir", "Patel", engineering, Role.LEAD, "Engineering Lead", True),
            ("dev", "Dev", "Kapoor", engineering, Role.MEMBER, "Senior Specialist", True),
            ("anika", "Anika", "Sen", engineering, Role.MEMBER, "Software Engineer", False),
            ("sam", "Sam", "Thomas", engineering, Role.MEMBER, "QA Engineer", False),
            ("tara", "Tara", "Iyer", operations, Role.LEAD, "Operations Lead", False),
            ("ria", "Ria", "Menon", operations, Role.MEMBER, "Program Associate", False),
            ("yusuf", "Yusuf", "Ali", operations, Role.MEMBER, "Delivery Coordinator", False),
            ("neha", "Neha", "Nair", operations, Role.MEMBER, "Senior Specialist", True),
            ("priya", "Priya", "Malhotra", None, Role.MANAGER, "Project Manager", False),
            ("leena", "Leena", "Das", None, Role.HR, "People Operations", False),
        ]
        users = get_user_model().objects
        staff = {}
        for username, first, last, team, role, designation, senior in specs:
            user = users.create_user(username=username, first_name=first, last_name=last, email=f"{username}@example.test")
            staff[username] = Staff.objects.create(user=user, sap_id=str(100000 + user.pk), team=team, role=role, designation=designation,
                                                  senior_specialist=senior, joined=joined)
        DemoClock.objects.create(pk=1)
        Holiday.objects.bulk_create([
            Holiday(date=today.replace(year=year, month=1, day=1), name="New Year’s Day")
            for year in range(today.year - 1, today.year + 2)
        ])
        annual_grants(today.year - 1)
        annual_grants(today.year)

        def record(username, category, start, end, status, reason, comment=""):
            person = staff[username]
            while not (days := working_dates(start, end)):
                start += timedelta(days=1)
                end += timedelta(days=1)
            for year in {day.year for day in days}:
                grant(person, year)
            reviewer = reviewer_for(person)
            leave = LeaveRequest.objects.create(staff=person, team=person.team, reviewer=reviewer,
                                               lead_reviewer=reviewer if person.role == Role.MEMBER else None,
                                               category=category, start=start, end=end, status=status, reason=reason,
                                               comment=comment, decided=timezone.now() if status != Status.PENDING else None)
            LeaveDay.objects.bulk_create([LeaveDay(request=leave, date=day) for day in days])

        def relative(username, category, offset, span, status, reason, comment=""):
            start = today + timedelta(days=offset)
            record(username, category, start, start + timedelta(days=span - 1), status, reason, comment)

        for offset, span, category, reason in [
            (-210, 2, Category.PLANNED, "Family visit"),
            (-147, 2, Category.UNPLANNED, "Personal commitments"),
            (-74, 3, Category.PLANNED, "Short break"),
            (-38, 1, Category.UNPLANNED, "Personal appointment"),
        ]:
            relative("maya", category, offset, span, Status.APPROVED, reason, "Approved.")
        relative("maya", Category.UNPLANNED, 8, 2, Status.PENDING, "Family commitment")
        relative("maya", Category.SICK, -21, 1, Status.REJECTED, "Personal appointment", "Please choose another day for sprint handover.")
        record("maya", Category.RESTRICTED, joined.replace(month=6, day=11), joined.replace(month=6, day=12),
               Status.APPROVED, "Personal leave", "Approved.")
        relative("nisha", Category.RESTRICTED, 4, 2, Status.PENDING, "Family visit")
        relative("eli", Category.PLANNED, -3, 5, Status.APPROVED, "Travel", "Coverage arranged.")
        relative("eli", Category.PLANNED, -56, 2, Status.APPROVED, "Travel")
        relative("arjun", Category.PLANNED, 10, 3, Status.PENDING, "Design leadership conference")
        relative("kabir", Category.UNPLANNED, 17, 1, Status.PENDING, "Family engagement")
        relative("anika", Category.UNPLANNED, 13, 2, Status.PENDING, "Personal commitments")
        relative("dev", Category.PLANNED, -8, 2, Status.APPROVED, "Advanced database workshop")
        relative("sam", Category.SICK, -22, 1, Status.APPROVED, "Personal appointment")
        relative("ria", Category.PLANNED, -9, 3, Status.APPROVED, "Annual break")
        relative("yusuf", Category.RESTRICTED, 20, 1, Status.PENDING, "Personal plans")
        expand_demo(today)
        self.stdout.write(self.style.SUCCESS("Loaded 110 team members, 12 team leads, one project manager, and one HR account."))
