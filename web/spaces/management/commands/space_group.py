# -*- coding: utf-8 -*-
"""
The group that keeps spaces, for example ParaNarra, and its members.

    python manage.py space_group ParaNarra --add USERNAME
    python manage.py space_group ParaNarra --remove USERNAME
    python manage.py space_group ParaNarra --keep TOKEN   (a space joins)
    python manage.py space_group ParaNarra                (who and what)
    python manage.py space_group ParaNarra --door paranarra --password PW
        --main TOKEN   (one line; --main new makes a main space)

Members need a real account (python manage.py createsuperuser, or /admin):
a guest of a space has no password. Or the group has a door: at
/spaces/door/<slug>/ (and /paranarra for ParaNarra) a person gives the
shared password, and the account of their browser joins the group, with
their own name. Meetings planned in the main space get a space each.

With an account, members log in at /login, then see the
spaces of the group at /spaces/group/<id>/, manage them and bring back what
was removed. They do not get staff rights.
"""
from optparse import make_option

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError

from spaces.models import GroupDoor, Space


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
        make_option("--door", help="slug of the door of the group"),
        make_option("--password", help="the shared password of the door"),
        make_option("--main", help="token of the main space, or new"),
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

        if options["door"] or options["password"] or options["main"]:
            self.door(group, options)

        door = GroupDoor.objects.filter(group=group).first()
        if door:
            self.stdout.write("door: /spaces/door/%s/  main space: %s" % (
                door.slug, door.main_space.get_absolute_url()
                if door.main_space else "-"))
        self.stdout.write("%s (id %d): /spaces/group/%d/" % (
            group.name, group.pk, group.pk))
        self.stdout.write("members: %s" % (", ".join(
            group.user_set.values_list("username", flat=True)) or "-"))
        for space in group.spaces.order_by("name"):
            self.stdout.write("  %s  %s" % (space.name,
                                            space.get_absolute_url()))

    def door(self, group, options):
        door = GroupDoor.objects.filter(group=group).first()
        if door is None:
            if not options["door"] or not options["password"]:
                raise CommandError("A new door needs --door and --password")
            door = GroupDoor(group=group)
        if options["door"]:
            door.slug = options["door"]
        if options["password"]:
            door.set_password(options["password"])
        main = options["main"]
        if main == "new":
            door.main_space = Space.objects.create(name=group.name,
                                                   group=group)
        elif main:
            door.main_space = Space.objects.filter(token=main).first()
            if door.main_space is None:
                raise CommandError("no space with the token %s" % main)
        if door.main_space:
            door.main_space.group = group
            door.main_space.branches_on = True
            door.main_space.save(update_fields=["group", "branches_on"])
        door.save()
