from decimal import Decimal
from django.contrib import admin
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient
from products.models import Product, StockMovement, StockMovementReason
from orders.admin import OrderAdmin
from orders.models import Order, OrderItem, OrderStatus
from orders.services import OrderService

User = get_user_model()

class OrderAPITest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin_user = User.objects.create_superuser(username='testadmin', email='a@t.com', password='p')
        self.customer1 = User.objects.create_user(username='alice', email='alice@t.com', password='p')
        self.customer2 = User.objects.create_user(username='bob', email='bob@t.com', password='p')

        self.p1 = Product.objects.create(
            name="Laptop",
            sku="LAP-001",
            price=Decimal("1000.00"),
            stock_quantity=10,
            is_active=True
        )
        self.p2 = Product.objects.create(
            name="Headphones",
            sku="AUD-002",
            price=Decimal("150.00"),
            stock_quantity=5,
            is_active=True
        )
        self.p_inactive = Product.objects.create(
            name="Deprecated Item",
            sku="DEP-003",
            price=Decimal("20.00"),
            stock_quantity=10,
            is_active=False
        )

    def test_create_order_success_reserves_stock(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Bob",
            "items": [
                {"product_id": self.p1.id, "quantity": 3},
                {"product_id": self.p2.id, "quantity": 2}
            ]
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['user'], self.customer1.id)
        self.assertEqual(response.data['customer_name'], "Bob")
        self.assertEqual(response.data['status'], "PENDING")
        self.assertEqual(len(response.data['items']), 2)
        self.assertEqual(Decimal(str(response.data['total_amount'])), Decimal("3300.00"))

        # Verify stock decremented
        self.p1.refresh_from_db()
        self.p2.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 7)
        self.assertEqual(self.p2.stock_quantity, 3)

    def test_customer_only_sees_own_orders(self):
        # Alice creates an order
        self.client.force_authenticate(user=self.customer1)
        self.client.post('/api/orders/', {
            "items": [{"product_id": self.p1.id, "quantity": 1}]
        }, format='json')

        # Bob creates an order
        self.client.force_authenticate(user=self.customer2)
        self.client.post('/api/orders/', {
            "items": [{"product_id": self.p1.id, "quantity": 1}]
        }, format='json')

        # When logged in as Bob, only 1 order (Bob's) is visible
        res_bob = self.client.get('/api/orders/')
        self.assertEqual(res_bob.status_code, status.HTTP_200_OK)
        self.assertEqual(res_bob.data['count'], 1)
        self.assertEqual(res_bob.data['results'][0]['customer_name'], 'bob')

        # When logged in as Alice, only 1 order (Alice's) is visible
        self.client.force_authenticate(user=self.customer1)
        res_alice = self.client.get('/api/orders/')
        self.assertEqual(res_alice.status_code, status.HTTP_200_OK)
        self.assertEqual(res_alice.data['count'], 1)
        self.assertEqual(res_alice.data['results'][0]['customer_name'], 'alice')

        # When logged in as Admin, ALL orders are visible
        self.client.force_authenticate(user=self.admin_user)
        res_admin = self.client.get('/api/orders/')
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        self.assertEqual(res_admin.data['count'], 2)

    def test_create_order_insufficient_stock_returns_409(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Charlie",
            "items": [
                {"product_id": self.p1.id, "quantity": 15}
            ]
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("Insufficient stock", str(response.data))

        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)
        self.assertEqual(Order.objects.count(), 0)

    def test_create_order_atomic_rollback_on_partial_failure(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "David",
            "items": [
                {"product_id": self.p1.id, "quantity": 4},
                {"product_id": self.p2.id, "quantity": 8}
            ]
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

        self.p1.refresh_from_db()
        self.p2.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)
        self.assertEqual(self.p2.stock_quantity, 5)
        self.assertEqual(Order.objects.count(), 0)

    def test_create_order_empty_items_rejected(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Eve",
            "items": []
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_order_zero_quantity_rejected(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Frank",
            "items": [{"product_id": self.p1.id, "quantity": 0}]
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_order_nonexistent_product_rejected(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Grace",
            "items": [{"product_id": 99999, "quantity": 1}]
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_order_inactive_product_rejected(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Helen",
            "items": [{"product_id": self.p_inactive.id, "quantity": 1}]
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cancel_pending_order_restores_stock(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Ivan",
            "items": [{"product_id": self.p1.id, "quantity": 3}]
        }
        res_create = self.client.post('/api/orders/', payload, format='json')
        order_id = res_create.data['id']
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 7)

        res_cancel = self.client.post(f'/api/orders/{order_id}/cancel/')
        self.assertEqual(res_cancel.status_code, status.HTTP_200_OK)
        self.assertEqual(res_cancel.data['status'], "CANCELLED")
        self.assertIsNotNone(res_cancel.data['cancelled_at'])

        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)

    def test_cancel_already_cancelled_order_returns_409_and_prevents_double_release(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "customer_name": "Julia",
            "items": [{"product_id": self.p1.id, "quantity": 4}]
        }
        res_create = self.client.post('/api/orders/', payload, format='json')
        order_id = res_create.data['id']

        res_cancel1 = self.client.post(f'/api/orders/{order_id}/cancel/')
        self.assertEqual(res_cancel1.status_code, status.HTTP_200_OK)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)

        res_cancel2 = self.client.post(f'/api/orders/{order_id}/cancel/')
        self.assertEqual(res_cancel2.status_code, status.HTTP_409_CONFLICT)

        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)

    def test_cancel_nonexistent_order_returns_404(self):
        self.client.force_authenticate(user=self.customer1)
        response = self.client.post('/api/orders/99999/cancel/')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_list_and_retrieve_orders(self):
        self.client.force_authenticate(user=self.customer1)
        self.client.post('/api/orders/', {
            "customer_name": "Kevin",
            "items": [{"product_id": self.p1.id, "quantity": 1}]
        }, format='json')

        res_list = self.client.get('/api/orders/')
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertEqual(res_list.data['count'], 1)

        order_id = res_list.data['results'][0]['id']
        res_detail = self.client.get(f'/api/orders/{order_id}/')
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data['customer_name'], "Kevin")

    def test_shop_view_and_logout(self):
        # Anonymous user visit
        res_anon = self.client.get('/shop/')
        self.assertEqual(res_anon.status_code, status.HTTP_200_OK)
        self.assertContains(res_anon, 'Log in')
        self.assertContains(res_anon, 'shop/styles.css')
        self.assertContains(res_anon, 'shop/app.js')

        # Authenticated user visit
        self.client.force_login(self.customer1)
        res_auth = self.client.get('/shop/')
        self.assertEqual(res_auth.status_code, status.HTTP_200_OK)
        self.assertContains(res_auth, 'Log out')
        self.assertContains(res_auth, 'csrfmiddlewaretoken')

        # Logout via POST
        res_logout = self.client.post('/api-auth/logout/?next=/shop/')
        self.assertEqual(res_logout.status_code, status.HTTP_302_FOUND)
        self.assertEqual(res_logout.headers.get('Location'), '/shop/')

    def test_admin_can_approve_pending_order(self):
        order = OrderService.create_order("CustomerA", [{"product_id": self.p1.id, "quantity": 2}])
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 8)

        # Non-staff customer attempt fails with 403
        self.client.force_authenticate(user=self.customer1)
        res_fail = self.client.post(f'/api/orders/{order.id}/approve/')
        self.assertEqual(res_fail.status_code, status.HTTP_403_FORBIDDEN)

        # Admin approve succeeds
        self.client.force_authenticate(user=self.admin_user)
        res_ok = self.client.post(f'/api/orders/{order.id}/approve/')
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ok.data['status'], 'APPROVED')
        self.assertIsNotNone(res_ok.data['approved_at'])

        # Stock remains reserved
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 8)

    def test_admin_can_reject_pending_order_restores_stock(self):
        order = OrderService.create_order("CustomerB", [{"product_id": self.p1.id, "quantity": 3}])
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 7)

        # Non-staff customer attempt fails with 403
        self.client.force_authenticate(user=self.customer1)
        res_fail = self.client.post(f'/api/orders/{order.id}/reject/')
        self.assertEqual(res_fail.status_code, status.HTTP_403_FORBIDDEN)

        # Admin reject succeeds & restores stock
        self.client.force_authenticate(user=self.admin_user)
        res_ok = self.client.post(f'/api/orders/{order.id}/reject/')
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ok.data['status'], 'REJECTED')
        self.assertIsNotNone(res_ok.data['rejected_at'])

        # Stock restored
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)

    def test_approve_or_reject_non_pending_order_returns_409(self):
        order = OrderService.create_order("CustomerC", [{"product_id": self.p1.id, "quantity": 1}])
        self.client.force_authenticate(user=self.admin_user)

        # Approve once
        res_app = self.client.post(f'/api/orders/{order.id}/approve/')
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)

        # Re-approve returns 409
        res_app2 = self.client.post(f'/api/orders/{order.id}/approve/')
        self.assertEqual(res_app2.status_code, status.HTTP_409_CONFLICT)

        # Reject approved order returns 409
        res_rej = self.client.post(f'/api/orders/{order.id}/reject/')
        self.assertEqual(res_rej.status_code, status.HTTP_409_CONFLICT)

    def test_anonymous_cannot_access_or_create_or_cancel_orders(self):
        order = OrderService.create_order(
            "alice",
            [{"product_id": self.p1.id, "quantity": 1}],
            user=self.customer1,
        )

        res_list = self.client.get('/api/orders/')
        self.assertEqual(res_list.status_code, status.HTTP_403_FORBIDDEN)

        res_create = self.client.post('/api/orders/', {
            "customer_name": "Anon",
            "items": [{"product_id": self.p1.id, "quantity": 1}],
        }, format='json')
        self.assertEqual(res_create.status_code, status.HTTP_403_FORBIDDEN)

        res_cancel = self.client.post(f'/api/orders/{order.id}/cancel/')
        self.assertEqual(res_cancel.status_code, status.HTTP_403_FORBIDDEN)

    def test_customer_cannot_cancel_another_customers_order(self):
        order = OrderService.create_order(
            "alice",
            [{"product_id": self.p1.id, "quantity": 2}],
            user=self.customer1,
        )
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 8)

        self.client.force_authenticate(user=self.customer2)
        res_cancel = self.client.post(f'/api/orders/{order.id}/cancel/')
        self.assertEqual(res_cancel.status_code, status.HTTP_404_NOT_FOUND)

        order.refresh_from_db()
        self.assertEqual(order.status, OrderStatus.PENDING)
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 8)

    def test_admin_can_cancel_any_pending_order(self):
        order = OrderService.create_order(
            "alice",
            [{"product_id": self.p1.id, "quantity": 2}],
            user=self.customer1,
        )
        self.client.force_authenticate(user=self.admin_user)
        res_cancel = self.client.post(f'/api/orders/{order.id}/cancel/')
        self.assertEqual(res_cancel.status_code, status.HTTP_200_OK)
        self.assertEqual(res_cancel.data['status'], OrderStatus.CANCELLED)

        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)

    def test_create_order_consolidates_duplicate_product_items(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "items": [
                {"product_id": self.p1.id, "quantity": 2},
                {"product_id": self.p1.id, "quantity": 3},
            ]
        }
        response = self.client.post('/api/orders/', payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(response.data['items']), 1)
        self.assertEqual(response.data['items'][0]['quantity'], 5)

        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 5)

    def test_cancel_and_reject_multi_item_order_restores_all_products(self):
        self.client.force_authenticate(user=self.customer1)
        order1 = OrderService.create_order(
            "alice",
            [
                {"product_id": self.p1.id, "quantity": 2},
                {"product_id": self.p2.id, "quantity": 3},
            ],
            user=self.customer1,
        )
        self.p1.refresh_from_db()
        self.p2.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 8)
        self.assertEqual(self.p2.stock_quantity, 2)

        res_cancel = self.client.post(f'/api/orders/{order1.id}/cancel/')
        self.assertEqual(res_cancel.status_code, status.HTTP_200_OK)
        self.p1.refresh_from_db()
        self.p2.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)
        self.assertEqual(self.p2.stock_quantity, 5)

        order2 = OrderService.create_order(
            "alice",
            [
                {"product_id": self.p1.id, "quantity": 2},
                {"product_id": self.p2.id, "quantity": 3},
            ],
            user=self.customer1,
        )
        self.client.force_authenticate(user=self.admin_user)
        res_reject = self.client.post(f'/api/orders/{order2.id}/reject/')
        self.assertEqual(res_reject.status_code, status.HTTP_200_OK)
        self.p1.refresh_from_db()
        self.p2.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 10)
        self.assertEqual(self.p2.stock_quantity, 5)

    def test_order_admin_queryset_prefetches_items_without_n_plus_1(self):
        for i in range(3):
            OrderService.create_order(
                f"Cust-{i}",
                [{"product_id": self.p1.id, "quantity": 1}, {"product_id": self.p2.id, "quantity": 1}],
                user=self.customer1,
            )

        request = RequestFactory().get('/admin/orders/order/')
        request.user = self.admin_user
        order_admin = OrderAdmin(Order, admin.site)

        with self.assertNumQueries(2):
            orders = list(order_admin.get_queryset(request))
            totals = [order.total_amount for order in orders]

        self.assertEqual(len(totals), 3)
        for total in totals:
            self.assertEqual(total, Decimal("1150.00"))

    def test_idempotency_key_prevents_duplicate_order_and_stock_deduction(self):
        self.client.force_authenticate(user=self.customer1)
        payload = {
            "items": [{"product_id": self.p1.id, "quantity": 2}],
        }
        res1 = self.client.post(
            '/api/orders/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='idem-key-123',
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        res2 = self.client.post(
            '/api/orders/',
            payload,
            format='json',
            HTTP_IDEMPOTENCY_KEY='idem-key-123',
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(res2.data['id'], res1.data['id'])
        self.assertEqual(res2.data['idempotency_key'], 'idem-key-123')
        self.assertEqual(Order.objects.count(), 1)

        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 8)

    def test_idempotency_key_cannot_be_reused_by_another_user(self):
        self.client.force_authenticate(user=self.customer1)
        res1 = self.client.post(
            '/api/orders/',
            {"items": [{"product_id": self.p1.id, "quantity": 1}]},
            format='json',
            HTTP_IDEMPOTENCY_KEY='shared-key-1',
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(user=self.customer2)
        res2 = self.client.post(
            '/api/orders/',
            {"items": [{"product_id": self.p1.id, "quantity": 1}]},
            format='json',
            HTTP_IDEMPOTENCY_KEY='shared-key-1',
        )
        self.assertEqual(res2.status_code, status.HTTP_409_CONFLICT)

    def test_stock_movements_recorded_for_reserve_cancel_and_reject(self):
        self.client.force_authenticate(user=self.customer1)
        res_create = self.client.post(
            '/api/orders/',
            {"items": [{"product_id": self.p1.id, "quantity": 2}]},
            format='json',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        order1_id = res_create.data['id']

        reserve_move = StockMovement.objects.get(order_id=order1_id, reason=StockMovementReason.RESERVE)
        self.assertEqual(reserve_move.delta, -2)
        self.assertEqual(reserve_move.stock_before, 10)
        self.assertEqual(reserve_move.stock_after, 8)
        self.assertEqual(reserve_move.actor, self.customer1)

        res_cancel = self.client.post(f'/api/orders/{order1_id}/cancel/')
        self.assertEqual(res_cancel.status_code, status.HTTP_200_OK)

        cancel_move = StockMovement.objects.get(order_id=order1_id, reason=StockMovementReason.CANCEL_RELEASE)
        self.assertEqual(cancel_move.delta, 2)
        self.assertEqual(cancel_move.stock_before, 8)
        self.assertEqual(cancel_move.stock_after, 10)
        self.assertEqual(cancel_move.actor, self.customer1)

        res_create2 = self.client.post(
            '/api/orders/',
            {"items": [{"product_id": self.p1.id, "quantity": 3}]},
            format='json',
        )
        self.assertEqual(res_create2.status_code, status.HTTP_201_CREATED)
        order2_id = res_create2.data['id']

        self.client.force_authenticate(user=self.admin_user)
        res_reject = self.client.post(f'/api/orders/{order2_id}/reject/')
        self.assertEqual(res_reject.status_code, status.HTTP_200_OK)

        reject_move = StockMovement.objects.get(order_id=order2_id, reason=StockMovementReason.REJECT_RELEASE)
        self.assertEqual(reject_move.delta, 3)
        self.assertEqual(reject_move.stock_before, 7)
        self.assertEqual(reject_move.stock_after, 10)
        self.assertEqual(reject_move.actor, self.admin_user)

    def test_demo_login_logs_in_customer_and_admin(self):
        res_cust = self.client.post('/shop/demo-login/', {'role': 'customer'})
        self.assertEqual(res_cust.status_code, status.HTTP_302_FOUND)
        self.assertEqual(res_cust.headers.get('Location'), '/shop/')
        res_shop_cust = self.client.get('/shop/')
        self.assertContains(res_shop_cust, 'Logged in as customer')

        res_adm = self.client.post('/shop/demo-login/', {'role': 'admin'})
        self.assertEqual(res_adm.status_code, status.HTTP_302_FOUND)
        self.assertEqual(res_adm.headers.get('Location'), '/shop/')
        res_shop_adm = self.client.get('/shop/')
        self.assertContains(res_shop_adm, 'Logged in as admin')

        with override_settings(ALLOW_DEMO_LOGIN=False):
            res_disabled = self.client.post('/shop/demo-login/', {'role': 'customer'})
            self.assertEqual(res_disabled.status_code, status.HTTP_403_FORBIDDEN)

    def test_idempotency_key_over_128_chars_returns_400(self):
        self.client.force_authenticate(user=self.customer1)
        long_key = 'k' * 129
        response = self.client.post(
            '/api/orders/',
            {"items": [{"product_id": self.p1.id, "quantity": 1}]},
            format='json',
            HTTP_IDEMPOTENCY_KEY=long_key,
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Idempotency-Key', response.data)

    def test_order_admin_bulk_approve_and_reject_actions(self):
        order_pending_approve = OrderService.create_order(
            "CustApprove", [{"product_id": self.p1.id, "quantity": 2}], user=self.customer1
        )
        order_pending_reject = OrderService.create_order(
            "CustReject", [{"product_id": self.p1.id, "quantity": 3}], user=self.customer1
        )
        order_already_approved = OrderService.create_order(
            "CustAlready", [{"product_id": self.p1.id, "quantity": 1}], user=self.customer1
        )
        OrderService.approve_order(order_already_approved.id)

        order_admin = OrderAdmin(Order, admin.site)
        request = RequestFactory().post('/admin/orders/order/')
        request.user = self.admin_user
        request.session = 'session'
        request._messages = FallbackStorage(request)

        order_admin.approve_selected_orders(
            request,
            Order.objects.filter(id__in=[order_pending_approve.id, order_already_approved.id]),
        )
        order_pending_approve.refresh_from_db()
        self.assertEqual(order_pending_approve.status, OrderStatus.APPROVED)

        order_admin.reject_selected_orders(
            request,
            Order.objects.filter(id__in=[order_pending_reject.id, order_already_approved.id]),
        )
        order_pending_reject.refresh_from_db()
        order_already_approved.refresh_from_db()
        self.assertEqual(order_pending_reject.status, OrderStatus.REJECTED)
        self.assertEqual(order_already_approved.status, OrderStatus.APPROVED)

        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock_quantity, 7)
        reject_move = StockMovement.objects.get(
            order=order_pending_reject,
            reason=StockMovementReason.REJECT_RELEASE,
        )
        self.assertEqual(reject_move.delta, 3)
        self.assertEqual(reject_move.actor, self.admin_user)

    def test_admin_login_and_user_permissions_work_without_auth_group_error(self):
        res_anon = self.client.get('/admin/login/')
        self.assertEqual(res_anon.status_code, status.HTTP_200_OK)

        self.client.force_login(self.customer1)
        self.assertEqual(self.customer1.get_all_permissions(), set())
        res_customer = self.client.get('/admin/login/?next=/admin/')
        self.assertEqual(res_customer.status_code, status.HTTP_200_OK)

        self.client.force_login(self.admin_user)
        res_admin = self.client.get('/admin/')
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)


