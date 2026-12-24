from rest_framework.routers import DefaultRouter
from .api_views import CustomerViewSet, TransactionViewSet

router = DefaultRouter()
router.register('customers', CustomerViewSet, basename='api-customer')
router.register('transactions', TransactionViewSet, basename='api-transaction')

urlpatterns = router.urls