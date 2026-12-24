from django.contrib import admin
from .models import Customer, ShopProfile, Transaction, Promise

# Register your models here.
admin.site.register(Customer)
admin.site.register(Transaction)
admin.site.register(ShopProfile)
admin.site.register(Promise)
