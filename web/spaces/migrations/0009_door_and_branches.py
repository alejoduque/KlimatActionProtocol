# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('auth', '0001_initial'),
        ('spaces', '0008_summary_import'),
    ]

    operations = [
        migrations.CreateModel(
            name='GroupDoor',
            fields=[
                ('id', models.AutoField(verbose_name='ID', serialize=False, auto_created=True, primary_key=True)),
                ('slug', models.SlugField(unique=True, max_length=40)),
                ('password', models.CharField(max_length=128)),
                ('group', models.OneToOneField(related_name=b'door', to='auth.Group')),
                ('main_space', models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='spaces.Space', null=True)),
            ],
            options={
            },
            bases=(models.Model,),
        ),
        migrations.AddField(
            model_name='meeting',
            name='branch',
            field=models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='spaces.Space', null=True),
            preserve_default=True,
        ),
        migrations.AddField(
            model_name='space',
            name='branches_on',
            field=models.BooleanField(default=False),
            preserve_default=True,
        ),
        migrations.AddField(
            model_name='space',
            name='parent',
            field=models.ForeignKey(related_name=b'branches', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='spaces.Space', null=True),
            preserve_default=True,
        ),
    ]
