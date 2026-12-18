from decimal import Decimal
from rest_framework import serializers
from .models import Product, StockMovement

class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = [
            'id',
            'name',
            'sku',
            'description',
            'price',
            'stock_quantity',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_price(self, value):
        if value <= Decimal('0.00'):
            raise serializers.ValidationError("Price must be strictly greater than 0.00.")
        return value

    def validate_stock_quantity(self, value):
        if value < 0:
            raise serializers.ValidationError("Stock quantity cannot be negative.")
        return value

    def validate_sku(self, value):
        sku = value.strip()
        if not sku:
            raise serializers.ValidationError("SKU cannot be blank or whitespace only.")
        return sku


class StockMovementSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    actor_username = serializers.SerializerMethodField()

    class Meta:
        model = StockMovement
        fields = [
            'id',
            'product',
            'product_sku',
            'order',
            'actor',
            'actor_username',
            'reason',
            'delta',
            'stock_before',
            'stock_after',
            'created_at',
        ]
        read_only_fields = fields

    def get_actor_username(self, obj):
        return obj.actor.username if obj.actor else None
