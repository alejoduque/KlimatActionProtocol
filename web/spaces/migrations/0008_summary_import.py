# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations


def anarlog_to_import(apps, schema_editor):
    Item = apps.get_model("spaces", "Item")
    Item.objects.filter(source="anarlog").update(source="import")


def import_to_anarlog(apps, schema_editor):
    Item = apps.get_model("spaces", "Item")
    Item.objects.filter(source="import").update(source="anarlog")


class Migration(migrations.Migration):
    """Anarlog is gone: summaries come in by hand (Muesli or any text)."""

    dependencies = [
        ('spaces', '0007_padrevision_slots'),
    ]

    operations = [
        migrations.RunPython(anarlog_to_import, import_to_anarlog),
        migrations.AlterField(
            model_name='item',
            name='source',
            field=models.CharField(default=b'upload', max_length=8, choices=[(b'upload', 'library'), (b'chat', 'chat'), (b'import', 'meeting summary')]),
        ),
        migrations.RemoveField(
            model_name='space',
            name='hook_key',
        ),
        migrations.RemoveField(
            model_name='space',
            name='anarlog_secret',
        ),
        migrations.RemoveField(
            model_name='space',
            name='anarlog_transcripts',
        ),
    ]
