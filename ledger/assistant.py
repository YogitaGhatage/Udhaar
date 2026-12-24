from datetime import date
from decimal import Decimal

from django.db.models import DecimalField, Max, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Customer, Transaction

ZERO = Value(Decimal('0'), output_field=DecimalField(max_digits=12, decimal_places=2))


def _f(x):
    return float(x or 0)


def build_tools(user):
    """Read-only functions the AI may call. Every one is locked to this shop."""
    today = timezone.localdate()

    def _rows():
        qs = (Customer.objects.filter(shop=user)
              .prefetch_related('transactions', 'promises')
              .annotate(
                  credit_total=Coalesce(Sum('transactions__amount',
                                            filter=Q(transactions__kind='credit')), ZERO),
                  paid_total=Coalesce(Sum('transactions__amount',
                                          filter=Q(transactions__kind='payment')), ZERO),
                  last_activity=Max('transactions__date')))
        return [(c, c.credit_total - c.paid_total) for c in qs]

    def _days_quiet(c):
        return (today - c.last_activity).days if c.last_activity else None

    def shop_overview() -> dict:
        """Shop-wide totals: number of customers, how many owe money, total outstanding in rupees,
        how much was collected this calendar month, and how many customers who owe money have had
        no activity for 30 or more days."""
        rows = _rows()
        owing = [(c, b) for c, b in rows if b > 0]
        collected = (Transaction.objects
                     .filter(customer__shop=user, kind='payment', date__gte=today.replace(day=1))
                     .aggregate(s=Sum('amount'))['s'])
        return {
            'today': today.isoformat(),
            'customers': len(rows),
            'customers_owing': len(owing),
            'total_outstanding': _f(sum((b for _, b in owing), Decimal('0'))),
            'collected_this_month': _f(collected),
            'owing_and_quiet_30_days': sum(1 for c, _ in owing if (_days_quiet(c) or 0) >= 30),
        }

    def list_debtors(limit: int = 10) -> dict:
        """Customers who owe money, biggest balance first. For each: balance in rupees, days since
        last activity, Udhaar score and label (Reliable, Watch, Risky or New) and any promise to pay.
        Use this to decide who to chase."""
        limit = max(1, min(int(limit), 25))
        owing = sorted(((c, b) for c, b in _rows() if b > 0),
                       key=lambda x: x[1], reverse=True)[:limit]
        out = []
        for c, b in owing:
            t, p = c.trust, c.active_promise
            out.append({
                'name': c.name, 'balance': _f(b),
                'days_since_last_activity': _days_quiet(c),
                'score': t['score'], 'score_label': t['label'],
                'promise': {'date': p.promised_date.isoformat(), 'status': p.status} if p else None,
            })
        return {'debtors': out}

    def customer_details(name: str) -> dict:
        """Full picture of one customer found by full or partial name: balance, credit limit,
        Udhaar score, average days they take to pay, age of their oldest unpaid credit, promise
        to pay, and their last 8 entries."""
        name = name.strip()[:100]
        matches = list(Customer.objects.filter(shop=user, name__icontains=name))
        exact = [c for c in matches if c.name.lower() == name.lower()]
        if len(exact) == 1:
            matches = exact
        if not matches:
            return {'error': f'No customer matches "{name}".'}
        if len(matches) > 1:
            return {'error': 'Several customers match.', 'candidates': [c.name for c in matches[:6]]}
        c = matches[0]
        t, p = c.trust, c.active_promise
        return {
            'name': c.name, 'balance': _f(c.balance),
            'credit_limit': _f(c.credit_limit) if c.credit_limit else None,
            'score': t['score'], 'score_label': t['label'],
            'avg_days_to_pay': round(t['avg_delay'], 1) if t['avg_delay'] is not None else None,
            'oldest_unpaid_days': t['oldest_days'],
            'promise': {'date': p.promised_date.isoformat(), 'status': p.status} if p else None,
            'recent_entries': [
                {'date': x.date.isoformat(), 'type': x.kind, 'amount': _f(x.amount), 'note': x.note[:60]}
                for x in c.transactions.all()[:8]],
        }

    def ledger_totals(start_date: str, end_date: str) -> dict:
        """Credit given and payments received between two dates, inclusive, written YYYY-MM-DD.
        Use for questions such as how much was collected in November or credit given last week."""
        try:
            start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        except ValueError:
            return {'error': 'Dates must look like YYYY-MM-DD.'}
        if end < start or (end - start).days > 3650:
            return {'error': 'Invalid date range.'}
        qs = Transaction.objects.filter(customer__shop=user, date__range=(start, end))

        def total(kind):
            return _f(qs.filter(kind=kind).aggregate(s=Sum('amount'))['s'])

        credit, paid = total('credit'), total('payment')
        return {'from': start.isoformat(), 'to': end.isoformat(), 'credit_given': credit,
                'payments_received': paid, 'net_change_in_outstanding': credit - paid}

    def overdue_customers(days: int = 30) -> dict:
        """Customers who owe money and have had no entries for at least the given number of days."""
        days = max(1, min(int(days), 3650))
        rows = [(c, b) for c, b in _rows()
                if b > 0 and c.last_activity and (today - c.last_activity).days >= days]
        rows.sort(key=lambda x: x[1], reverse=True)
        return {'days': days, 'customers': [
            {'name': c.name, 'balance': _f(b), 'days_quiet': _days_quiet(c)} for c, b in rows[:25]]}

    def promises_to_watch() -> dict:
        """Customers who still owe money and promised a date to pay: which promises are broken
        (date passed and not paid) and which are still pending."""
        broken, pending = [], []
        for c, b in _rows():
            p = c.active_promise
            if b <= 0 or not p:
                continue
            item = {'name': c.name, 'balance': _f(b), 'promised_date': p.promised_date.isoformat()}
            status = p.status
            if status == 'broken':
                broken.append(item)
            elif status == 'pending':
                pending.append(item)
        return {'broken': broken, 'pending': pending}

    return [shop_overview, list_debtors, customer_details,
            ledger_totals, overdue_customers, promises_to_watch]