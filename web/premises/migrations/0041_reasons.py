# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
import django.core.validators


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('premises', '0040_italian_german'),
    ]

    operations = [
        migrations.CreateModel(
            name='Comment',
            fields=[
                ('id', models.AutoField(verbose_name='ID', serialize=False, auto_created=True, primary_key=True)),
                ('is_deleted', models.BooleanField(default=False)),
                ('deleted_at', models.DateTimeField(null=True, blank=True)),
                ('text', models.TextField()),
                ('is_anonymous', models.BooleanField(default=False)),
                ('created', models.DateTimeField(default=django.utils.timezone.now)),
                ('premise', models.ForeignKey(related_name=b'comments', to='premises.Premise')),
                ('user', models.ForeignKey(related_name=b'premise_comments', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['id'],
            },
            bases=(models.Model,),
        ),
        migrations.CreateModel(
            name='PremiseRevision',
            fields=[
                ('id', models.AutoField(verbose_name='ID', serialize=False, auto_created=True, primary_key=True)),
                ('version', models.IntegerField()),
                ('kind', models.CharField(max_length=12, choices=[(b'created', b'created'), (b'edited', b'edited'), (b'moved', b'moved'), (b'typed', b'typed'), (b'accepted', b'accepted'), (b'removed', b'removed'), (b'restored', b'restored')])),
                ('text', models.TextField(default=b'', blank=True)),
                ('premise_type', models.IntegerField()),
                ('position', models.FloatField(null=True, blank=True)),
                ('sources', models.TextField(default=b'', blank=True)),
                ('by_anonymous', models.BooleanField(default=False)),
                ('created', models.DateTimeField(default=django.utils.timezone.now)),
                ('by', models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to=settings.AUTH_USER_MODEL, null=True)),
                ('parent', models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='premises.Premise', null=True)),
                ('premise', models.ForeignKey(related_name=b'revisions', to='premises.Premise')),
            ],
            options={
                'ordering': ['-id'],
            },
            bases=(models.Model,),
        ),
        migrations.CreateModel(
            name='PremiseSignal',
            fields=[
                ('id', models.AutoField(verbose_name='ID', serialize=False, auto_created=True, primary_key=True)),
                ('kind', models.IntegerField(choices=[(0, b'agree'), (1, b'unsure'), (2, b'object')])),
                ('updated', models.DateTimeField(default=django.utils.timezone.now)),
                ('premise', models.ForeignKey(related_name=b'signals', to='premises.Premise')),
                ('user', models.ForeignKey(related_name=b'+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
            },
            bases=(models.Model,),
        ),
        migrations.CreateModel(
            name='Proposal',
            fields=[
                ('id', models.AutoField(verbose_name='ID', serialize=False, auto_created=True, primary_key=True)),
                ('base_version', models.IntegerField()),
                ('kind', models.CharField(default=b'edit', max_length=8, choices=[(b'edit', b'edit'), (b'move', b'move'), (b'remove', b'remove')])),
                ('text', models.TextField(null=True, blank=True)),
                ('premise_type', models.IntegerField(null=True, blank=True)),
                ('move_parent', models.BooleanField(default=False)),
                ('sources', models.TextField(null=True, blank=True)),
                ('is_anonymous', models.BooleanField(default=False)),
                ('status', models.CharField(default=b'pending', max_length=10, choices=[(b'pending', b'pending'), (b'accepted', b'accepted'), (b'declined', b'declined'), (b'withdrawn', b'withdrawn')])),
                ('decided_at', models.DateTimeField(null=True, blank=True)),
                ('auto', models.BooleanField(default=False)),
                ('due_at', models.DateTimeField(null=True, blank=True)),
                ('created', models.DateTimeField(default=django.utils.timezone.now)),
                ('by', models.ForeignKey(related_name=b'proposals', to=settings.AUTH_USER_MODEL)),
                ('decided_by', models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to=settings.AUTH_USER_MODEL, null=True)),
                ('objectors', models.ManyToManyField(related_name=b'+', to=settings.AUTH_USER_MODEL, blank=True)),
                ('parent', models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='premises.Premise', null=True)),
                ('premise', models.ForeignKey(related_name=b'proposals', to='premises.Premise')),
            ],
            options={
                'ordering': ['id'],
            },
            bases=(models.Model,),
        ),
        migrations.AlterUniqueTogether(
            name='premisesignal',
            unique_together=set([('premise', 'user')]),
        ),
        migrations.AddField(
            model_name='premiserevision',
            name='proposal',
            field=models.ForeignKey(related_name=b'+', on_delete=django.db.models.deletion.SET_NULL, blank=True, to='premises.Proposal', null=True),
            preserve_default=True,
        ),
        migrations.AddField(
            model_name='contention',
            name='revision',
            field=models.IntegerField(default=0),
            preserve_default=True,
        ),
        migrations.AddField(
            model_name='premise',
            name='is_anonymous',
            field=models.BooleanField(default=False),
            preserve_default=True,
        ),
        migrations.AddField(
            model_name='premise',
            name='position',
            field=models.FloatField(null=True, blank=True),
            preserve_default=True,
        ),
        migrations.AddField(
            model_name='premise',
            name='version',
            field=models.IntegerField(default=0),
            preserve_default=True,
        ),
    ]
