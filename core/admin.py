from django.contrib import admin
from .models import Activity, DailyUpdate, ActivityReschedule

@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "location", "start_date", "end_date", "status", "progress")
    list_filter = ("category", "status")
    readonly_fields = ("actual_volume", "progress", "status")
    search_fields = ("name", "location", "responsible")

@admin.register(DailyUpdate)
class DailyUpdateAdmin(admin.ModelAdmin):
    list_display = ("activity", "update_date", "actual_volume", "progress", "review_status", "created_by", "reviewed_by")
    list_filter = ("review_status", "status", "update_date")
    search_fields = ("activity__name", "created_by__username", "occurrence")
    readonly_fields = ("created_at", "reviewed_at")


@admin.register(ActivityReschedule)
class ActivityRescheduleAdmin(admin.ModelAdmin):
    list_display = ("activity", "old_start_date", "old_end_date", "new_start_date", "new_end_date", "changed_by", "changed_at")
    list_filter = ("changed_at",)
    search_fields = ("activity__name", "reason", "changed_by__username")
    readonly_fields = ("activity", "old_start_date", "old_end_date", "new_start_date", "new_end_date", "reason", "changed_by", "changed_at")
