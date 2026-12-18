from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter

from common.permissions import IsAdminOrReadOnly
from .models import Product
from .serializers import ProductSerializer, StockMovementSerializer

class ProductViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing products and stock levels (US-001 / TASK-001..TASK-005).
    - Admins (is_staff=True): Full access and can see all products (active + inactive).
    - Customers / Anonymous: Read-only access and ONLY see active products (is_active=True).
    """
    serializer_class = ProductSerializer
    permission_classes = [IsAdminOrReadOnly]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['is_active']
    search_fields = ['name', 'sku', 'description']
    ordering_fields = ['id', 'name', 'price', 'stock_quantity', 'created_at']
    ordering = ['-created_at']

    def get_queryset(self):
        user = self.request.user
        if user and (user.is_staff or user.is_superuser):
            return Product.objects.all()
        # Customers and guests only see active products
        return Product.objects.filter(is_active=True)

    def perform_destroy(self, instance):
        """
        Soft-delete product by setting is_active=False (TASK-002 soft delete).
        """
        instance.soft_delete()

    @action(detail=True, methods=['get'], url_path='movements', permission_classes=[permissions.IsAdminUser])
    def movements(self, request, pk=None):
        """
        Return paginated stock movement audit history for a product (admin only).
        """
        product = self.get_object()
        queryset = product.stock_movements.select_related('product', 'actor', 'order')
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = StockMovementSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = StockMovementSerializer(queryset, many=True)
        return Response(serializer.data)
