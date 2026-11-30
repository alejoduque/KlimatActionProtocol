# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('auth', '0001_initial'),
        ('spaces', '0002_item_relation'),
    ]

    operations = [
        migrations.AddField(
            model_name='space',
            name='group',
            field=models.ForeignKey(related_name='spaces', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='auth.Group', null=True),
            preserve_default=True,
        ),
    ]
