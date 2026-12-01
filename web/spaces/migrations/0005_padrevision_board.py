# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations


class Migration(migrations.Migration):

    dependencies = [
        ('spaces', '0004_meeting'),
    ]

    operations = [
        migrations.AddField(
            model_name='padrevision',
            name='board',
            field=models.TextField(default='', blank=True),
        ),
    ]
