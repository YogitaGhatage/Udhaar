from django.urls import path
from django.views.generic import TemplateView
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('dashboard/', views.customer_list, name='customer_list'),
    path('customers/new/', views.customer_create, name='customer_create'),
    path('customers/<int:pk>/', views.customer_detail, name='customer_detail'),
    path('customers/<int:pk>/edit/', views.customer_edit, name='customer_edit'),
    path('customers/<int:pk>/delete/', views.customer_delete, name='customer_delete'),
    path('customers/<int:pk>/statement/', views.customer_statement, name='customer_statement'),
    path('entries/<int:pk>/edit/', views.transaction_edit, name='transaction_edit'),
    path('entries/<int:pk>/delete/', views.transaction_delete, name='transaction_delete'),
    path('settings/', views.shop_settings, name='shop_settings'),
    path('p/<str:token>/', views.pay_page, name='pay_page'),
    path('signup/', views.signup, name='signup'),
    path('about/', TemplateView.as_view(template_name='ledger/about.html'), name='about'),
    path('privacy/', TemplateView.as_view(template_name='ledger/privacy.html'), name='privacy'),
    path('quick/', views.quick_entry, name='quick_entry'),
    path('p/<str:token>/promise/', views.make_promise, name='make_promise'),
    path('quick/confirm/', views.quick_confirm, name='quick_confirm'),
    path('import/photo/', views.import_photo, name='import_photo'),
    path('assistant/', views.assistant_page, name='assistant'),
    path('assistant/ask/', views.assistant_ask, name='assistant_ask'),
]