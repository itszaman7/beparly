from django.contrib import admin

from .models import StockLocation


@admin.register(StockLocation)
class StockLocationAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'type', 'is_default', 'is_active')
    list_filter = ('type', 'is_default', 'is_active')
    search_fields = ('name', 'business__name')
    # Shop lifecycle changes go through the Stock screen so cash and audit updates commit together.
    readonly_fields = ('business', 'name', 'type', 'is_default', 'is_active', 'created_at', 'updated_at')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
