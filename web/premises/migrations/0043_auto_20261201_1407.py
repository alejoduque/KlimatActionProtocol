# -*- coding: utf-8 -*-
from __future__ import unicode_literals

from django.db import models, migrations
import django.core.validators


class Migration(migrations.Migration):

    dependencies = [
        ('premises', '0042_position_data'),
    ]

    operations = [
        migrations.AlterField(
            model_name='contention',
            name='owner',
            field=models.CharField(help_text='\nThe person, group or document that makes the claim.<br> Examples: <ul> <li>IPCC Sixth Assessment Report</li> <li>Climate strike group, Bern</li> <li>Neighbourhood assembly</li> </ul>\n', max_length=255, null=True, verbose_name='Original Discourse', blank=True),
        ),
        migrations.AlterField(
            model_name='contention',
            name='sources',
            field=models.TextField(help_text='\nWhere the claim comes from: a URL, a book or a newspaper. Sources help other people to check the claim.\n', null=True, verbose_name='Sources', blank=True),
        ),
        migrations.AlterField(
            model_name='contention',
            name='title',
            field=models.CharField(help_text='\nThe claim that the group discusses. Write one clear sentence. Other people add reasons for or against it.<br> Examples: <ul> <li>The city must stop building new car parks.</li> <li>Our campaign uses only free software.</li> <li>Each neighbourhood needs a shared tool library.</li> </ul>\n', max_length=255, verbose_name='Argument'),
        ),
        migrations.AlterField(
            model_name='premise',
            name='premise_type',
            field=models.IntegerField(default=1, help_text='\n\nSelect the type of reason: <ul> <li>because: a reason that supports the claim.</li> <li>but: a reason against the claim.</li> <li>however: more information or a condition.</li> <li>and so: a result of the claim. It takes the claim further.</li> <li>on the contrary: the opposite claim.</li> <li>in other words: the claim in different words, to make sure that you understand it.</li> <li>what do we mean by: a question about the meaning of one word.</li> <li>what if: a different possibility.</li> </ul>\n', verbose_name='Premise Type', choices=[(0, 'but'), (1, 'because'), (2, 'however'), (3, 'and so'), (4, 'on the contrary'), (5, 'in other words'), (6, 'what do we mean by'), (7, 'what if')]),
        ),
        migrations.AlterField(
            model_name='premise',
            name='sources',
            field=models.TextField(help_text='\nExample: IPCC AR6 Synthesis Report, 2023\n', null=True, verbose_name='Sources', blank=True),
        ),
        migrations.AlterField(
            model_name='premise',
            name='text',
            field=models.TextField(blank=True, help_text='\nWrite one reason in one or two short sentences. Example: Car parks use land that the city can use for trees and housing.\n', null=True, verbose_name='Premise Content', validators=[django.core.validators.MaxLengthValidator(300)]),
        ),
        migrations.AlterField(
            model_name='report',
            name='fallacy_type',
            field=models.CharField(default=b'Wrong Direction', choices=[(b'BeggingTheQuestion,', 'Begging The Question'), (b'IrrelevantConclusion', 'Irrelevant Conclusion'), (b'FallacyOfIrrelevantPurpose', 'Fallacy Of Irrelevant Purpose'), (b'FallacyOfRedHerring', 'Fallacy Of Red Herring'), (b'ArgumentAgainstTheMan', 'Argument Against TheMan'), (b'PoisoningTheWell', 'Poisoning The Well'), (b'FallacyOfTheBeard', 'Fallacy Of The Beard'), (b'FallacyOfSlipperySlope', 'Fallacy Of Slippery Slope'), (b'FallacyOfFalseCause', 'Fallacy Of False Cause'), (b'FallacyOfPreviousThis', 'Fallacy Of Previous This'), (b'JointEffect', 'Joint Effect'), (b'WrongDirection', 'Wrong Direction'), (b'FalseAnalogy', 'False Analogy'), (b'SlothfulInduction', 'Slothful Induction'), (b'AppealToBelief', 'Appeal To Belief'), (b'PragmaticFallacy', 'Pragmatic Fallacy'), (b'FallacyOfIsToOught', 'Fallacy Of Is To Ought'), (b'ArgumentFromForce', 'Argument From Force'), (b'ArgumentToPity', 'Argument To Pity'), (b'PrejudicialLanguage', 'Prejudicial Language'), (b'FallacyOfSpecialPleading', 'Fallacy Of Special Pleading'), (b'AppealToAuthority', 'Appeal To Authority')], max_length=255, help_text='\nSelect the type of error in the reasoning. For more information, read the <a href="https://en.wikipedia.org/wiki/List_of_fallacies">list of fallacies</a>.\n', null=True, verbose_name='Fallacy Type'),
        ),
    ]
