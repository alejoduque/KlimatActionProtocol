# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('spaces', '0003_space_group'),
    ]

    operations = [
        migrations.CreateModel(
            name='Meeting',
            fields=[
                ('id', models.AutoField(verbose_name='ID', serialize=False, auto_created=True, primary_key=True)),
                ('title', models.CharField(max_length=200, verbose_name='title')),
                ('starts_at', models.DateTimeField()),
                ('ends_at', models.DateTimeField()),
                ('note', models.TextField(blank=True)),
                ('created_by_name', models.CharField(max_length=30, blank=True)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('created_by', models.ForeignKey(related_name='+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to=settings.AUTH_USER_MODEL, null=True)),
                ('session', models.ForeignKey(related_name='meetings', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='spaces.Session', null=True)),
                ('space', models.ForeignKey(related_name='meetings', to='spaces.Space')),
            ],
            options={
                'ordering': ['starts_at', 'id'],
            },
            bases=(models.Model,),
        ),
    ]
