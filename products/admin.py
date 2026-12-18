from django.contrib import admin
from .models import Product, StockMovement, StockMovementReason

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'sku', 'price', 'stock_quantity', 'is_active', 'created_at')
    list_filter = ('is_active', 'created_at')
    search_fields = ('name', 'sku', 'description')
    readonly_fields = ('created_at', 'updated_at')
    list_editable = ('price', 'stock_quantity', 'is_active')

    def save_model(self, request, obj, form, change):
        old_stock = None
        if change and obj.pk:
            old_stock = (
                Product.objects.filter(pk=obj.pk)
                .values_list('stock_quantity', flat=True)
                .first()
            )
        super().save_model(request, obj, form, change)
        if old_stock is not None and old_stock != obj.stock_quantity:
            StockMovement.objects.create(
                product=obj,
                actor=request.user,
                reason=StockMovementReason.ADMIN_ADJUST,
                delta=obj.stock_quantity - old_stock,
                stock_before=old_stock,
                stock_after=obj.stock_quantity,
            )


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'product',
        'reason',
        'delta',
        'stock_before',
        'stock_after',
        'order',
        'actor',
        'created_at',
    )
    list_filter = ('reason', 'created_at')
    search_fields = ('product__name', 'product__sku')
    readonly_fields = (
        'product',
        'order',
        'actor',
        'reason',
        'delta',
        'stock_before',
        'stock_after',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
