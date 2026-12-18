import importlib.util
from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect
from rest_framework.routers import DefaultRouter

from products.views import ProductViewSet
from orders.views import OrderViewSet, demo_login_view, shop_view

router = DefaultRouter()
router.register(r'products', ProductViewSet, basename='product')
router.register(r'orders', OrderViewSet, basename='order')

def root_redirect(request):
    return redirect('/shop/')

urlpatterns = [
    path('', root_redirect, name='root-redirect'),
    path('shop/', shop_view, name='shop'),
    path('shop/demo-login/', demo_login_view, name='demo-login'),
    path('admin/', admin.site.urls),
    path('api-auth/', include('rest_framework.urls')),
    path('api/', include(router.urls)),
]

if importlib.util.find_spec('drf_spectacular') is not None:
    from drf_spectacular.views import (
        SpectacularAPIView,
        SpectacularRedocView,
        SpectacularSwaggerView,
    )

    urlpatterns += [
        path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
        path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
        path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
    ]
