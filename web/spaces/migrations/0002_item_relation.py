# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations


class Migration(migrations.Migration):

    dependencies = [
        ('spaces', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='item',
            name='relation',
            field=models.CharField(default='', max_length=16, blank=True),
            preserve_default=True,
        ),
    ]
