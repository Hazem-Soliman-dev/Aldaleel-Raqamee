from django.db.models import Q
from django.shortcuts import render
from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter

from products.models import Product
from .models import Order
from .serializers import OrderCreateSerializer, OrderDetailSerializer
from .services import OrderService
from common.exceptions import InvalidOrderStateException


def shop_view(request):
    """
    Interactive visual storefront for customers to browse active products,
    pick multiple products with quantities, place atomic stock reservations,
    and view/cancel ONLY their own orders in real-time.
    """
    products = Product.objects.filter(is_active=True)
    if request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser):
        orders = Order.objects.prefetch_related('items__product').all()[:30]
    elif request.user.is_authenticated:
        names = [request.user.username]
        if request.user.get_full_name():
            names.append(request.user.get_full_name())
        orders = Order.objects.prefetch_related('items__product').filter(
            Q(user=request.user) | Q(user__isnull=True, customer_name__in=names)
        )[:30]
    else:
        orders = Order.objects.none()

    return render(request, 'shop.html', {
        'products': products,
        'orders': orders,
        'user': request.user,
    })


class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for managing Orders and Stock Reservations.
    - Admins: See all orders across all customers.
    - Authenticated Customers: Automatically isolated to ONLY see/cancel their own orders.
    - Anonymous / Unauthenticated users: Denied access (IsAuthenticated required).
    """
    serializer_class = OrderDetailSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status']
    search_fields = ['customer_name', 'id']
    ordering_fields = ['id', 'created_at', 'status']
    ordering = ['-created_at']

    def get_queryset(self):
        user = self.request.user
        queryset = Order.objects.prefetch_related('items__product')
        if user and (user.is_staff or user.is_superuser):
            # Admins see all orders
            return queryset.all()
        names = [user.username]
        if user.get_full_name():
            names.append(user.get_full_name())
        return queryset.filter(Q(user=user) | Q(user__isnull=True, customer_name__in=names))

    def create(self, request, *args, **kwargs):
        """
        Create order and reserve stock atomically (US-002).
        If customer_name is omitted, defaults to user's full name or username.
        """
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        if not data.get('customer_name') and request.user and request.user.is_authenticated:
            data['customer_name'] = request.user.get_full_name() or request.user.username

        serializer = OrderCreateSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        order = OrderService.create_order(
            customer_name=serializer.validated_data['customer_name'],
            items_data=serializer.validated_data['items'],
            user=request.user,
        )

        order_detailed = Order.objects.prefetch_related('items__product').get(id=order.id)
        output_serializer = OrderDetailSerializer(order_detailed)
        return Response(output_serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='approve', permission_classes=[permissions.IsAdminUser])
    def approve(self, request, pk=None):
        """
        Approve a PENDING order by administrator. Stock remains reserved.
        """
        order = OrderService.approve_order(order_id=pk)
        order_detailed = Order.objects.prefetch_related('items__product').get(id=order.id)
        output_serializer = OrderDetailSerializer(order_detailed)
        return Response(output_serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='reject', permission_classes=[permissions.IsAdminUser])
    def reject(self, request, pk=None):
        """
        Reject a PENDING order by administrator and release reserved stock back to catalog.
        """
        order = OrderService.reject_order(order_id=pk)
        order_detailed = Order.objects.prefetch_related('items__product').get(id=order.id)
        output_serializer = OrderDetailSerializer(order_detailed)
        return Response(output_serializer.data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        """
        Cancel a PENDING order and safely release reserved stock (US-003).
        Scoped via get_object() so customers can only cancel their own orders.
        """
        order = self.get_object()
        order = OrderService.cancel_order(order_id=order.id)
        order_detailed = Order.objects.prefetch_related('items__product').get(id=order.id)
        output_serializer = OrderDetailSerializer(order_detailed)
        return Response(output_serializer.data, status=status.HTTP_200_OK)
