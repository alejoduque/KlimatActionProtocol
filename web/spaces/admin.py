from django.contrib import admin, messages
from django.utils.timezone import now

from spaces.models import (Item, ItemRevision, LogEntry, PadRevision,
                           Session, Space)


def purge_files(modeladmin, request, queryset):
    """Takes the stored file off the disk. This cannot be undone."""
    if not request.user.is_superuser:
        modeladmin.message_user(
            request, "Only a superuser can delete stored files for good.",
            messages.ERROR)
        return
    for item in queryset.exclude(file=""):
        item.file.delete(save=False)
        item.size = 0
        item.sha256 = ""
        item.file = None
        item.save(update_fields=["file", "size", "sha256"])

purge_files.short_description = "Delete the stored files of these items"


def restore_items(modeladmin, request, queryset):
    """Brings removed items back in their space."""
    for item in queryset.filter(removed_at__isnull=False):
        item.removed_at = None
        item.save(update_fields=["removed_at"])
        LogEntry.objects.create(space=item.space, session=item.session,
                                item=item, actor=request.user,
                                actor_name=request.user.get_username(),
                                action="item_restored", detail=item.title)

restore_items.short_description = "Bring the removed items back"


def remove_items(modeladmin, request, queryset):
    queryset.filter(removed_at__isnull=True).update(removed_at=now())

remove_items.short_description = "Remove these items (they can come back)"


class RemovedFilter(admin.SimpleListFilter):
    title = "removed"
    parameter_name = "removed"

    def lookups(self, request, model_admin):
        return (("yes", "removed"), ("no", "in the space"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(removed_at__isnull=False)
        if self.value() == "no":
            return queryset.filter(removed_at__isnull=True)
        return queryset


class SpaceAdmin(admin.ModelAdmin):
    list_display = ("name", "group", "creator", "created_at")
    list_filter = ("group",)
    search_fields = ("name",)
    raw_id_fields = ("creator", "contention")
    exclude = ("token", "hook_key", "anarlog_secret")


class ItemAdmin(admin.ModelAdmin):
    list_display = ("title", "space", "kind", "size", "author_name",
                    "created_at", "removed_at")
    list_filter = (RemovedFilter, "kind", "source", "space__group")
    search_fields = ("title", "filename", "url")
    raw_id_fields = ("space", "session", "author")
    actions = [restore_items, remove_items, purge_files]


class ReadOnlyAdmin(admin.ModelAdmin):
    """History: to read and to find things again, never to change."""

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class SessionAdmin(ReadOnlyAdmin):
    list_display = ("title", "space", "started_at", "ended_at")
    list_filter = ("space__group",)
    search_fields = ("title", "space__name")


class PadRevisionAdmin(ReadOnlyAdmin):
    list_display = ("session", "created_at")
    search_fields = ("text", "session__title")
    exclude = ("state",)

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields
                if field.name != "state"]


class ItemRevisionAdmin(ReadOnlyAdmin):
    list_display = ("item", "author_name", "created_at")
    search_fields = ("title", "body")


class LogEntryAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "space", "actor_name", "action", "detail")
    list_filter = ("action", "space__group")
    search_fields = ("detail", "space__name")


admin.site.register(Space, SpaceAdmin)
admin.site.register(Item, ItemAdmin)
admin.site.register(Session, SessionAdmin)
admin.site.register(PadRevision, PadRevisionAdmin)
admin.site.register(ItemRevision, ItemRevisionAdmin)
admin.site.register(LogEntry, LogEntryAdmin)
