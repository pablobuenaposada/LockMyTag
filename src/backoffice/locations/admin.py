from django.contrib import admin
from django.utils.html import format_html

from places.learning import learn_places

from .models import Tag, TagLocation


class TagAdmin(admin.ModelAdmin):
    exclude = ("id",)
    readonly_fields = ("created", "modified")
    list_display = ("name", "emoji", "who_can_see", "places_enabled")
    list_editable = ("places_enabled",)
    filter_horizontal = ("viewers",)

    @admin.display(description="shared with")
    def who_can_see(self, obj):
        names = [user.username for user in obj.viewers.all()]
        return ", ".join(names) if names else "—"

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("viewers")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Learn straight away rather than leaving the tag with no places until
        # the learner's next round. Also runs for the tick box in the list.
        if obj.places_enabled and "places_enabled" in form.changed_data:
            learn_places(obj)


class TagLocationAdmin(admin.ModelAdmin):
    readonly_fields = ("created", "modified")
    list_display = (
        "id",
        "tag__name",
        "battery_badge",
        "latitude",
        "longitude",
        "timestamp",
        "google_maps_link",
    )
    list_filter = ["tag__name", "timestamp"]
    ordering = ["-timestamp"]

    def google_maps_link(self, obj):
        return format_html(
            '<a href="{}" target="_blank">{}</a>',
            obj.google_maps_url,
            obj.google_maps_url,
        )

    def battery_badge(self, obj):
        color_by_level = {
            TagLocation.BatteryLevel.FULL: "#16a34a",
            TagLocation.BatteryLevel.MEDIUM: "#ca8a04",
            TagLocation.BatteryLevel.LOW: "#ea580c",
            TagLocation.BatteryLevel.VERY_LOW: "#dc2626",
        }
        label = obj.get_battery_display() if obj.battery else "None"
        color = color_by_level.get(obj.battery, "#6b7280")
        return format_html(
            '<span style="color: {}; font-weight: 600;">{}</span>', color, label
        )

    battery_badge.short_description = "battery"
    battery_badge.admin_order_field = "battery"


admin.site.register(Tag, TagAdmin)
admin.site.register(TagLocation, TagLocationAdmin)
