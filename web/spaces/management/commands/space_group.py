# -*- coding: utf-8 -*-
"""
The group that keeps spaces, for example ParaNarra, and its members.

    python manage.py space_group ParaNarra --add USERNAME
    python manage.py space_group ParaNarra --remove USERNAME
    python manage.py space_group ParaNarra --keep TOKEN   (a space joins)
    python manage.py space_group ParaNarra                (who and what)

Members need a real account (python manage.py createsuperuser, or /admin):
a guest of a space has no password. Members log in at /login, then see the
spaces of the group at /spaces/group/<id>/, manage them and bring back what
was removed. They do not get staff rights.
"""
from optparse import make_option

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError

from spaces.models import Space


class Command(BaseCommand):
    args = "GROUP"
    help = __doc__
    option_list = BaseCommand.option_list + (
        make_option("--add", action="append", default=[],
                    help="username of a new member"),
        make_option("--remove", action="append", default=[],
                    help="username of a member who leaves"),
        make_option("--keep", action="append", default=[],
                    help="token of a space the group keeps"),
    )

    def handle(self, *args, **options):
        if len(args) != 1:
            raise CommandError("Give the name of the group, e.g. ParaNarra")
        group, created = Group.objects.get_or_create(name=args[0])
        if created:
            self.stdout.write("made the group %s (id %d)" % (group.name, group.pk))
        users = get_user_model().objects
        for username in options["add"]:
            try:
                user = users.get(username=username)
            except users.model.DoesNotExist:
                raise CommandError("no account %s" % username)
            if not user.has_usable_password():
                self.stderr.write("%s has no password: give one in /admin "
                                  "so they can log in" % username)
            user.groups.add(group)
        for username in options["remove"]:
            user = users.filter(username=username).first()
            if user:
                user.groups.remove(group)
        for token in options["keep"]:
            updated = Space.objects.filter(token=token).update(group=group)
            if not updated:
                raise CommandError("no space with the token %s" % token)

        self.stdout.write("%s (id %d): /spaces/group/%d/" % (
            group.name, group.pk, group.pk))
        self.stdout.write("members: %s" % (", ".join(
            group.user_set.values_list("username", flat=True)) or "-"))
        for space in group.spaces.order_by("name"):
            self.stdout.write("  %s  %s" % (space.name,
                                            space.get_absolute_url()))
