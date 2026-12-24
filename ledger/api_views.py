from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Customer, Transaction
from .serializers import CustomerSerializer, TransactionSerializer



class CustomerViewSet(viewsets.ModelViewSet):
    serializer_class = CustomerSerializer

    def get_queryset(self):
        return Customer.objects.filter(shop=self.request.user)

    def perform_create(self, serializer):
        serializer.save(shop=self.request.user)

    @action(detail=True, methods=['get'])
    def transactions(self, request, pk=None):
        customer = self.get_object()
        data = TransactionSerializer(
            customer.transactions.all(), many=True,
            context={'request': request}).data
        return Response(data)


class TransactionViewSet(viewsets.ModelViewSet):
    serializer_class = TransactionSerializer

    def get_queryset(self):
        return Transaction.objects.filter(customer__shop=self.request.user)