from django.contrib import admin
from groupbuy.models import GroupBuyCampaign, GroupBuyParticipation


class ParticipationInline(admin.TabularInline):
    model = GroupBuyParticipation
    extra = 0


@admin.register(GroupBuyCampaign)
class GroupBuyCampaignAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "title",
        "vendor",
        "product",
        "group_unit_price",
        "min_threshold_qty",
        "status",
        "deadline",
    )
    list_filter = ("status", "vendor")
    inlines = [ParticipationInline]
