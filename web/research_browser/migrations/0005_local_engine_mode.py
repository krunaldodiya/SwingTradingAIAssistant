# Generated for Milestone B Slice 2 local-engine fail-closed mode.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("research_browser", "0004_backtest_run"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="researchjob",
            name="job_execution_mode_allowlist",
        ),
        migrations.AlterField(
            model_name="researchjob",
            name="execution_mode",
            field=models.CharField(
                choices=[
                    ("SANDBOXED_FIXTURE", "Sandboxed fixture"),
                    ("LOCAL_ENGINE", "Local engine"),
                    ("UNAVAILABLE", "Unavailable"),
                ],
                default="SANDBOXED_FIXTURE",
                max_length=32,
            ),
        ),
        migrations.AddConstraint(
            model_name="researchjob",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "execution_mode__in",
                        ["SANDBOXED_FIXTURE", "LOCAL_ENGINE", "UNAVAILABLE"],
                    )
                ),
                name="job_execution_mode_allowlist",
            ),
        ),
    ]
