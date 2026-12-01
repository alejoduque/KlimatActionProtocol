# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations
import django.utils.timezone
import django.db.models.deletion
from django.conf import settings


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('premises', '0043_auto_20261201_1407'),
        ('spaces', '0005_padrevision_board'),
    ]

    operations = [
        migrations.CreateModel(
            name='SessionReason',
            fields=[
                ('id', models.AutoField(verbose_name='ID', serialize=False, auto_created=True, primary_key=True)),
                ('action', models.CharField(max_length=10, choices=[(b'added', b'added'), (b'changed', b'changed'), (b'commented', b'commented'), (b'proposed', b'proposed'), (b'removed', b'removed')])),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('by', models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to=settings.AUTH_USER_MODEL, null=True)),
                ('premise', models.ForeignKey(related_name=b'session_marks', to='premises.Premise')),
                ('session', models.ForeignKey(related_name=b'reasons', to='spaces.Session')),
            ],
            options={
                'ordering': ['id'],
            },
            bases=(models.Model,),
        ),
        migrations.AddField(
            model_name='space',
            name='owns_claim',
            field=models.BooleanField(default=False),
            preserve_default=True,
        ),
    ]
