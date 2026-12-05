import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F


def transfer_data(apps, schema_editor):
    db = schema_editor.connection.alias
    staff = apps.get_model("leaveboard", "Staff").objects.using(db)
    staff.bulk_update(
        [person for person in assign_sap_ids(staff.only("pk").iterator())], ["sap_id"]
    )
    apps.get_model("leaveboard", "LeaveYear").objects.using(db).update(
        annual=F("casual") + F("earned") + F("academic") + F("other"), restricted=2
    )
    requests = apps.get_model("leaveboard", "LeaveRequest").objects.using(db)
    for previous, replacement in (
        ("casual", "unplanned"), ("earned", "planned"), ("academic", "planned"), ("other", "unplanned")
    ):
        requests.filter(category=previous).update(category=replacement)
    requests.filter(staff__role="member", reviewer__role="lead").update(lead_reviewer_id=F("reviewer_id"))


def assign_sap_ids(people):
    for person in people:
        person.sap_id = str(100000 + person.pk)
        yield person


class Migration(migrations.Migration):
    dependencies = [("leaveboard", "0003_remove_staff_workweek")]

    operations = [
        migrations.AddField("staff", "sap_id", models.CharField("SAP ID", max_length=20, null=True)),
        migrations.AddField("leaveyear", "annual", models.PositiveSmallIntegerField(default=0), preserve_default=False),
        migrations.AddField("leaveyear", "restricted", models.PositiveSmallIntegerField(default=0), preserve_default=False),
        migrations.AddField("leaverequest", "lead_approved", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("leaverequest", "lead_comment", models.CharField(blank=True, max_length=500)),
        migrations.AddField("leaverequest", "lead_reviewer", models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
            related_name="lead_reviews", to="leaveboard.staff",
        )),
        migrations.RunPython(transfer_data),
        migrations.AlterField("staff", "sap_id", models.CharField("SAP ID", max_length=20, unique=True)),
        migrations.AlterField("leaverequest", "category", models.CharField(max_length=10, choices=[
            ("planned", "Planned"), ("unplanned", "Unplanned"), ("sick", "Sick"),
            ("restricted", "Restricted Holiday"),
        ])),
        migrations.AlterField("notification", "text", models.CharField(max_length=300)),
        migrations.RemoveField("leaveyear", "casual"),
        migrations.RemoveField("leaveyear", "earned"),
        migrations.RemoveField("leaveyear", "academic"),
        migrations.RemoveField("leaveyear", "other"),
    ]
