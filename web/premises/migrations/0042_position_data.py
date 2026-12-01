# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import migrations


def number_siblings(apps, schema_editor):
    """Every reason gets a place among its siblings, in the order of writing."""
    Premise = apps.get_model("premises", "Premise")
    last = {}
    for premise in Premise.objects.order_by("date_creation", "id").only(
            "id", "argument", "parent"):
        key = (premise.argument_id, premise.parent_id)
        last[key] = last.get(key, 0.0) + 1024.0
        Premise.objects.filter(pk=premise.pk).update(position=last[key])


def nothing(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('premises', '0041_reasons'),
    ]

    operations = [
        migrations.RunPython(number_siblings, nothing),
    ]
