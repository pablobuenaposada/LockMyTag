from django.contrib import admin, messages
from django.utils.html import format_html

from safe_places.learning import learn_places

from .models import SafePlace


class SafePlaceAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "tag__name",
        "label",
        "ignored",
        "source",
        "radius",
        "hours_spent",
        "days_seen",
        "last_seen",
        "google_maps_link",
    )
    list_editable = ("label", "ignored")
    list_filter = ["tag__name", "source", "ignored"]
    ordering = ["tag__name", "-hours_spent"]
    # Anything added here is drawn by a person, so it stays manual
    readonly_fields = (
        "source",
        "hours_spent",
        "days_seen",
        "first_seen",
        "last_seen",
        "created",
        "modified",
    )
    actions = ["relearn"]

    def get_readonly_fields(self, request, obj=None):
        # A learned place's shape is the learner's to keep up to date
        if obj and obj.source == SafePlace.Source.LEARNED:
            return (
                "tag",
                "latitude",
                "longitude",
                "radius",
            ) + self.readonly_fields
        return self.readonly_fields

    @admin.display(description="map")
    def google_maps_link(self, obj):
        return format_html('<a href="{}" target="_blank">open</a>', obj.google_maps_url)

    @admin.action(description="Relearn safe places for the selected places' tags")
    def relearn(self, request, queryset):
        tags = {place.tag for place in queryset.select_related("tag")}
        for tag in tags:
            learn_places(tag)
        self.message_user(
            request,
            f"Relearned safe places for {', '.join(tag.name for tag in tags)}",
            messages.SUCCESS,
        )


admin.site.register(SafePlace, SafePlaceAdmin)
