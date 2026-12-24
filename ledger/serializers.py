from rest_framework import serializers
from .models import Customer, Transaction


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = ['id', 'customer', 'kind', 'amount', 'date', 'note']

    def validate_customer(self, customer):
        # A shop may only add entries to its own customers
        if customer.shop != self.context['request'].user:
            raise serializers.ValidationError('Customer not found.')
        return customer


class CustomerSerializer(serializers.ModelSerializer):
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Customer
        fields = ['id', 'name', 'phone', 'notes', 'balance', 'created_at']
        read_only_fields = ['created_at']