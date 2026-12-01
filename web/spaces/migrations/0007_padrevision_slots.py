# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations


class Migration(migrations.Migration):

    dependencies = [
        ('spaces', '0006_claim_in_space'),
    ]

    operations = [
        migrations.AddField(
            model_name='padrevision',
            name='slots',
            field=models.TextField(default=b'', blank=True),
            preserve_default=True,
        ),
    ]
