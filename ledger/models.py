import secrets
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Max, Sum
from django.urls import reverse
from django.utils import timezone

from .reminders import build_message

LANGUAGES = [('en', 'English'), ('hi', 'हिन्दी'), ('mr', 'मराठी')]


class ShopProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile'
    )
    shop_name = models.CharField(max_length=100, blank=True)
    upi_id = models.CharField('UPI ID', max_length=60, blank=True)
    language = models.CharField(
        'Default reminder language',
        max_length=2,
        choices=LANGUAGES,
        default='en'
    )

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.shop_name or self.user.get_username()


def profile_of(user):
    try:
        return user.profile
    except ObjectDoesNotExist:
        return None


class Customer(models.Model):
    shop = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='customers'
    )
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=15, blank=True)
    language = models.CharField(max_length=2, choices=LANGUAGES, blank=True)
    notes = models.CharField(max_length=200, blank=True)

    credit_limit = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Warn me when this customer owes more than this.'
    )

    token = models.CharField(
        max_length=32,
        unique=True,
        null=True,
        blank=True,
        editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = secrets.token_urlsafe(16)
        super().save(*args, **kwargs)

    @property
    def balance(self):
        """Credit given minus payments received. Always calculated, never stored."""
        def total(kind):
            return self.transactions.filter(kind=kind).aggregate(
                s=Sum('amount')
            )['s'] or Decimal('0')

        return total('credit') - total('payment')

    @property
    def shop_display_name(self):
        p = profile_of(self.shop)
        return p.display_name if p else self.shop.get_username()

    @property
    def effective_language(self):
        if self.language:
            return self.language
        p = profile_of(self.shop)
        return p.language if p else 'en'

    @property
    def days_since_activity(self):
        last = getattr(self, 'last_activity', None)
        if last is None:
            last = self.transactions.aggregate(m=Max('date'))['m']
        return (timezone.localdate() - last).days if last else 0

    @property
    def pay_url(self):
        if not self.token:
            return ''
        return settings.SITE_URL.rstrip('/') + reverse(
            'pay_page',
            args=[self.token]
        )

    @property
    def reminder_message(self):
        amount = getattr(self, 'balance_due', None)
        if amount is None:
            amount = self.balance

        return build_message(
            lang=self.effective_language,
            name=self.name,
            shop=self.shop_display_name,
            amount=amount,
            days=self.days_since_activity,
            link=self.pay_url
        )

    @property
    def whatsapp_link(self):
        digits = ''.join(ch for ch in self.phone if ch.isdigit())

        if len(digits) == 10:
            digits = '91' + digits

        if len(digits) < 11:
            return ''

        return f"https://wa.me/{digits}?text={quote(self.reminder_message)}"

    @property
    def trust(self):
        from .scoring import analyse
        return analyse(list(self.transactions.all()))

    @property
    def active_promise(self):
        promises = list(self.promises.all())
        return promises[0] if promises else None

    @property
    def pending_promise(self):
        p = self.active_promise
        return p if p and p.status == 'pending' else None

    @property
    def limit_used_pct(self):
        if not self.credit_limit:
            return 0
        return max(
            0,
            min(100, int(self.balance / self.credit_limit * 100))
        )


class Transaction(models.Model):
    CREDIT = 'credit'
    PAYMENT = 'payment'

    KIND_CHOICES = [
        (CREDIT, 'Credit given'),
        (PAYMENT, 'Payment received')
    ]

    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name='transactions'
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    date = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        return f'{self.get_kind_display()} ₹{self.amount} - {self.customer}'


class Promise(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name='promises'
    )
    promised_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def status(self):
        """kept / pending / broken, worked out from the ledger itself."""
        customer = self.customer

        if customer.balance <= 0:
            return 'kept'

        made_on = timezone.localtime(self.created_at).date()

        paid_in_time = customer.transactions.filter(
            kind='payment',
            date__gte=made_on,
            date__lte=self.promised_date
        ).exists()

        if paid_in_time:
            return 'kept'

        return (
            'broken'
            if self.promised_date < timezone.localdate()
            else 'pending'
        )