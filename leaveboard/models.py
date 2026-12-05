from django.conf import settings
from django.db import models


class Role(models.TextChoices):
    MEMBER = "member", "Team Member"
    LEAD = "lead", "Team Lead"
    MANAGER = "manager", "Project Manager"
    HR = "hr", "HR"


class Category(models.TextChoices):
    PLANNED = "planned", "Planned"
    UNPLANNED = "unplanned", "Unplanned"
    SICK = "sick", "Sick"
    RESTRICTED = "restricted", "Restricted Holiday"

    @property
    def pool(self):
        return "restricted" if self == self.RESTRICTED else "annual"


class Status(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    WITHDRAWN = "withdrawn", "Withdrawn"


class Team(models.Model):
    name = models.CharField(max_length=60, unique=True)
    emoji = models.CharField(max_length=16)
    summary = models.CharField(max_length=150)

    def __str__(self):
        return self.name


class Staff(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    sap_id = models.CharField("SAP ID", max_length=20, unique=True)
    team = models.ForeignKey(Team, on_delete=models.PROTECT, null=True, blank=True)
    team_lead = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="direct_reports")
    role = models.CharField(max_length=10, choices=Role.choices)
    designation = models.CharField(max_length=70)
    senior_specialist = models.BooleanField(default=False)
    joined = models.DateField()

    @property
    def name(self):
        return self.user.get_full_name() or self.user.username

    @property
    def display_name(self):
        return f"{self.name} · SAP {self.sap_id}"

    def __str__(self):
        return self.display_name


class LeaveYear(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name="leave_years")
    year = models.PositiveSmallIntegerField()
    annual = models.PositiveSmallIntegerField()
    restricted = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["staff", "year"], name="unique_staff_leave_year")]


class LeaveRequest(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name="leaves")
    team = models.ForeignKey(Team, on_delete=models.PROTECT)
    reviewer = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name="reviews")
    lead_reviewer = models.ForeignKey(Staff, on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="lead_reviews")
    lead_approved = models.DateTimeField(null=True, blank=True)
    lead_comment = models.CharField(max_length=500, blank=True)
    category = models.CharField(max_length=10, choices=Category.choices)
    start = models.DateField()
    end = models.DateField()
    reason = models.TextField(max_length=500)
    attachment = models.FileField(upload_to="proofs/", blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    comment = models.CharField(max_length=500, blank=True)
    submitted = models.DateTimeField(auto_now_add=True)
    decided = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted", "-pk"]

    @property
    def day_count(self):
        return len(self.days.all())

    @property
    def is_pending(self):
        return self.status == Status.PENDING

    @property
    def approval_status(self):
        if not self.is_pending:
            return self.get_status_display()
        if self.lead_reviewer_id and not self.lead_approved:
            return "Pending Team Lead"
        return "Pending Project Manager"


class LeaveDay(models.Model):
    request = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE, related_name="days")
    date = models.DateField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["request", "date"], name="unique_request_date")]


class Holiday(models.Model):
    date = models.DateField(unique=True)
    name = models.CharField(max_length=70)


class Notification(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="notifications")
    text = models.CharField(max_length=300)
    leave = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    read = models.BooleanField(default=False)


class DemoClock(models.Model):
    override = models.DateField(null=True, blank=True)
