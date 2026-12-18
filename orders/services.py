from collections import defaultdict
from django.db import transaction
from django.utils import timezone
from django.http import Http404
from rest_framework import serializers

from common.exceptions import InsufficientStockException, InvalidOrderStateException
from products.models import Product, StockMovement, StockMovementReason
from .models import Order, OrderItem, OrderStatus

class OrderService:
    """
    Business logic service for atomic order creation, stock reservation, and order cancellation.
    Enforces ACID guarantees with row-level locks (select_for_update) and deadlock prevention.
    """

    @classmethod
    def create_order(
        cls,
        customer_name: str,
        items_data: list[dict],
        user=None,
        idempotency_key: str | None = None,
    ) -> Order:
        """
        Atomically reserves stock and creates an order with its line items.

        - US-002 / TASK-005, TASK-006: Create order + items
        - TASK-007, TASK-008: Validate and reserve stock
        - TASK-009: Prevent negative stock
        - TASK-010: Handle concurrent requests safely with select_for_update
        - TASK-011: Rollback failed operations completely if any item fails
        """
        if not items_data:
            raise serializers.ValidationError({"items": "Order must contain at least one item."})

        customer_name = customer_name.strip()
        if not customer_name:
            raise serializers.ValidationError({"customer_name": "Customer name cannot be empty."})

        idempotency_key = idempotency_key.strip() or None if idempotency_key else None

        # Consolidate requested quantities per product
        consolidated = defaultdict(int)
        for item in items_data:
            pid = item['product_id']
            qty = item['quantity']
            if qty <= 0:
                raise serializers.ValidationError({"items": f"Item quantity must be greater than 0 for product ID {pid}."})
            consolidated[pid] += qty

        # Sort product IDs to ensure a deterministic lock acquisition order and prevent deadlocks
        sorted_product_ids = sorted(consolidated.keys())

        with transaction.atomic():
            if idempotency_key:
                existing = Order.objects.filter(idempotency_key=idempotency_key).first()
                if existing:
                    if user is not None and existing.user_id is not None and existing.user_id != user.id:
                        raise InvalidOrderStateException(
                            "Idempotency-Key has already been used by another user."
                        )
                    existing._was_created = False
                    return existing

            # Acquire row-level locks on requested products
            products_qs = Product.objects.select_for_update().filter(id__in=sorted_product_ids)
            product_map = {p.id: p for p in products_qs}

            # Check that all products exist
            for pid in sorted_product_ids:
                if pid not in product_map:
                    raise serializers.ValidationError({"items": f"Product with ID {pid} was not found."})

            # Check that all products are active
            for pid, product in product_map.items():
                if not product.is_active:
                    raise serializers.ValidationError({
                        "items": f"Product '{product.name}' (SKU: {product.sku}) is inactive and cannot be ordered."
                    })

            # Validate stock availability for all items before making any modifications
            for pid, required_qty in consolidated.items():
                product = product_map[pid]
                if product.stock_quantity < required_qty:
                    # TASK-009, TASK-011: Insufficient stock raises 409 Conflict and rolls back transaction
                    raise InsufficientStockException(
                        product_id=product.id,
                        sku=product.sku,
                        requested=required_qty,
                        available=product.stock_quantity
                    )

            # Deduct stock for all products in a single bulk update
            now = timezone.now()
            products_to_update = []
            movement_snapshots = []
            for pid in sorted_product_ids:
                product = product_map[pid]
                qty = consolidated[pid]
                stock_before = product.stock_quantity
                stock_after = stock_before - qty
                product.stock_quantity = stock_after
                product.updated_at = now
                products_to_update.append(product)
                movement_snapshots.append((product, stock_before, qty, stock_after))
            Product.objects.bulk_update(products_to_update, ['stock_quantity', 'updated_at'])

            # Create the order record with PENDING status
            order = Order.objects.create(
                user=user,
                customer_name=customer_name,
                status=OrderStatus.PENDING,
                idempotency_key=idempotency_key,
            )

            # Create order item records with unit_price snapshots (consolidated per product)
            order_items = [
                OrderItem(
                    order=order,
                    product=product_map[pid],
                    quantity=consolidated[pid],
                    unit_price=product_map[pid].price,
                )
                for pid in sorted_product_ids
            ]
            OrderItem.objects.bulk_create(order_items)

            # Record stock reservation movements
            StockMovement.objects.bulk_create([
                StockMovement(
                    product=product,
                    order=order,
                    actor=user,
                    reason=StockMovementReason.RESERVE,
                    delta=-qty,
                    stock_before=stock_before,
                    stock_after=stock_after,
                )
                for product, stock_before, qty, stock_after in movement_snapshots
            ])

            order._was_created = True
            return order

    @classmethod
    def approve_order(cls, order_id: int) -> Order:
        """
        Atomically approves a PENDING order by an administrator.
        The reserved stock remains finalized.
        """
        with transaction.atomic():
            try:
                order = Order.objects.select_for_update().get(id=order_id)
            except Order.DoesNotExist:
                raise Http404(f"Order #{order_id} not found.")

            if order.status != OrderStatus.PENDING:
                raise InvalidOrderStateException(
                    f"Order #{order_id} cannot be approved because its current status is '{order.status}'. "
                    f"Only orders in 'PENDING' status can be approved."
                )

            order.status = OrderStatus.APPROVED
            order.approved_at = timezone.now()
            order.save(update_fields=['status', 'approved_at', 'updated_at'])
            return order

    @classmethod
    def _release_stock_and_transition(
        cls,
        order_id: int,
        target_status: str,
        timestamp_field: str,
        action_label: str,
        movement_reason: str,
        actor=None,
    ) -> Order:
        """
        Atomically transition a PENDING order to a terminal release status (REJECTED/CANCELLED)
        and restore all reserved product stock using deterministic row locks.
        """
        with transaction.atomic():
            try:
                order = Order.objects.select_for_update().get(id=order_id)
            except Order.DoesNotExist:
                raise Http404(f"Order #{order_id} not found.")

            if order.status != OrderStatus.PENDING:
                raise InvalidOrderStateException(
                    f"Order #{order_id} cannot be {action_label} because its current status is '{order.status}'. "
                    f"Only orders in 'PENDING' status can be {action_label}."
                )

            items = list(order.items.all())
            restored = defaultdict(int)
            for item in items:
                restored[item.product_id] += item.quantity

            product_ids = sorted(restored.keys())
            products_qs = Product.objects.select_for_update().filter(id__in=product_ids)
            product_map = {p.id: p for p in products_qs}

            now = timezone.now()
            products_to_update = []
            movement_snapshots = []
            for pid in product_ids:
                product = product_map.get(pid)
                if product:
                    qty = restored[pid]
                    stock_before = product.stock_quantity
                    stock_after = stock_before + qty
                    product.stock_quantity = stock_after
                    product.updated_at = now
                    products_to_update.append(product)
                    movement_snapshots.append((product, stock_before, qty, stock_after))
            if products_to_update:
                Product.objects.bulk_update(products_to_update, ['stock_quantity', 'updated_at'])

            order.status = target_status
            setattr(order, timestamp_field, now)
            order.save(update_fields=['status', timestamp_field, 'updated_at'])

            if movement_snapshots:
                StockMovement.objects.bulk_create([
                    StockMovement(
                        product=product,
                        order=order,
                        actor=actor,
                        reason=movement_reason,
                        delta=qty,
                        stock_before=stock_before,
                        stock_after=stock_after,
                    )
                    for product, stock_before, qty, stock_after in movement_snapshots
                ])
            return order

    @classmethod
    def reject_order(cls, order_id: int, actor=None) -> Order:
        """
        Atomically rejects a PENDING order by an administrator and restores reserved stock.
        """
        return cls._release_stock_and_transition(
            order_id=order_id,
            target_status=OrderStatus.REJECTED,
            timestamp_field='rejected_at',
            action_label='rejected',
            movement_reason=StockMovementReason.REJECT_RELEASE,
            actor=actor,
        )

    @classmethod
    def cancel_order(cls, order_id: int, actor=None) -> Order:
        """
        Atomically cancels a PENDING order and restores reserved stock.

        - US-003 / TASK-012: Cancel order
        - TASK-013: Restore stock
        - TASK-014: Prevent double release
        - TASK-015: Handle invalid state transitions (409 Conflict if not PENDING)
        """
        return cls._release_stock_and_transition(
            order_id=order_id,
            target_status=OrderStatus.CANCELLED,
            timestamp_field='cancelled_at',
            action_label='cancelled',
            movement_reason=StockMovementReason.CANCEL_RELEASE,
            actor=actor,
        )
