import re
import logging
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlencode
from django.conf import settings
from . import ai
from django.core.cache import cache
from django.http import JsonResponse
from .assistant import build_tools

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import DecimalField, ExpressionWrapper, F, Max, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CustomerForm, ShopProfileForm, SignUpForm, TransactionForm
from .models import Customer, Promise, ShopProfile, Transaction, profile_of

logger = logging.getLogger(__name__)

MONEY = DecimalField(max_digits=12, decimal_places=2)
ZERO = Value(Decimal('0'), output_field=MONEY)


def home(request):
    if request.user.is_authenticated:
        return redirect('customer_list')
    return render(request, 'ledger/home.html')


def signup(request):
    if request.user.is_authenticated:
        return redirect('customer_list')
    form = SignUpForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        ShopProfile.objects.create(user=user, shop_name=form.cleaned_data['shop_name'])
        login(request, user)
        messages.success(request, 'Welcome to Udhaar! Add your first customer to get started.')
        return redirect('customer_list')
    return render(request, 'registration/signup.html', {'form': form})


@login_required
def customer_list(request):
    customers = list(
        Customer.objects.filter(shop=request.user)
        .select_related('shop__profile')
        .prefetch_related('transactions', 'promises')
        .annotate(
            credit_total=Coalesce(Sum('transactions__amount',
                                      filter=Q(transactions__kind='credit')), ZERO),
            paid_total=Coalesce(Sum('transactions__amount',
                                    filter=Q(transactions__kind='payment')), ZERO),
            last_activity=Max('transactions__date'),
        )
        .annotate(balance_due=ExpressionWrapper(
            F('credit_total') - F('paid_total'), output_field=MONEY))
    )

    try:
        days = max(1, int(request.GET.get('days', 30)))
    except ValueError:
        days = 30
    today = timezone.localdate()
    cutoff = today - timedelta(days=days)

    debtors = [c for c in customers if c.balance_due > 0]
    total_outstanding = sum((c.balance_due for c in debtors), Decimal('0'))
    top_debtors = sorted(debtors, key=lambda c: c.balance_due, reverse=True)[:5]
    overdue = [c for c in debtors if c.last_activity and c.last_activity <= cutoff]

    broken_promises, pending_promises = [], []
    for c in debtors:
        p = c.active_promise
        if p:
            status = p.status
            if status == 'broken':
                broken_promises.append(p)
            elif status == 'pending':
                pending_promises.append(p)

    collected = (Transaction.objects
                 .filter(customer__shop=request.user, kind='payment',
                         date__gte=today.replace(day=1))
                 .aggregate(s=Sum('amount'))['s'] or Decimal('0'))

    show_overdue = request.GET.get('overdue') == '1'
    q = request.GET.get('q', '').strip()
    listed = overdue if show_overdue else customers
    if q:
        listed = [c for c in listed if q.lower() in c.name.lower() or q in c.phone]

    return render(request, 'ledger/customer_list.html', {
        'customers': listed,
        'customer_count': len(customers),
        'total_outstanding': total_outstanding,
        'collected': collected,
        'top_debtors': top_debtors,
        'overdue_count': len(overdue),
        'overdue_ids': {c.pk for c in overdue},
        'broken_promises': broken_promises,
        'pending_promises': pending_promises,
        'show_overdue': show_overdue,
        'days': days,
        'q': q,
    })

@login_required
def customer_create(request):
    form = CustomerForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        customer = form.save(commit=False)
        customer.shop = request.user
        customer.save()
        messages.success(request, 'Customer added.')
        return redirect('customer_detail', pk=customer.pk)
    return render(request, 'ledger/customer_form.html',
                  {'form': form, 'title': 'Add customer'})


@login_required
def customer_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk, shop=request.user)
    form = TransactionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        txn = form.save(commit=False)
        txn.customer = customer
        txn.save()
        messages.success(request, 'Entry saved.')
        _warn_if_over_limit(request, customer, txn)
        return redirect('customer_detail', pk=customer.pk)
    return render(request, 'ledger/customer_detail.html', {
        'customer': customer,
        'form': form,
        'transactions': customer.transactions.all(),
    })


def _warn_if_over_limit(request, customer, txn):
    if txn.kind == 'credit' and customer.credit_limit and customer.balance > customer.credit_limit:
        messages.warning(
            request,
            f'{customer.name} now owes ₹{customer.balance:,.0f}, above the '
            f'₹{customer.credit_limit:,.0f} limit you set. Think before giving more credit.')


@login_required
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk, shop=request.user)
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Customer updated.')
        return redirect('customer_detail', pk=customer.pk)
    return render(request, 'ledger/customer_form.html',
                  {'form': form, 'title': 'Edit customer'})


@login_required
@require_POST
def customer_delete(request, pk):
    customer = get_object_or_404(Customer, pk=pk, shop=request.user)
    customer.delete()
    messages.success(request, 'Customer deleted.')
    return redirect('customer_list')


@login_required
def transaction_edit(request, pk):
    txn = get_object_or_404(Transaction, pk=pk, customer__shop=request.user)
    form = TransactionForm(request.POST or None, instance=txn)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Entry updated.')
        return redirect('customer_detail', pk=txn.customer_id)
    return render(request, 'ledger/transaction_form.html',
                  {'form': form, 'customer': txn.customer})


@login_required
@require_POST
def transaction_delete(request, pk):
    txn = get_object_or_404(Transaction, pk=pk, customer__shop=request.user)
    customer_id = txn.customer_id
    txn.delete()
    messages.success(request, 'Entry deleted.')
    return redirect('customer_detail', pk=customer_id)


@login_required
def customer_statement(request, pk):
    customer = get_object_or_404(Customer, pk=pk, shop=request.user)
    rows, running = [], Decimal('0')
    for t in customer.transactions.order_by('date', 'id'):
        running += t.amount if t.kind == 'credit' else -t.amount
        rows.append({'txn': t, 'running': running})
    return render(request, 'ledger/statement.html', {
        'customer': customer, 'rows': rows,
        'balance': running, 'today': timezone.localdate(),
    })


@login_required
def shop_settings(request):
    profile, _ = ShopProfile.objects.get_or_create(user=request.user)
    form = ShopProfileForm(request.POST or None, instance=profile)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Settings saved.')
        return redirect('shop_settings')
    return render(request, 'ledger/shop_settings.html', {'form': form})


def pay_page(request, token):
    """Public page for a customer. The unguessable token is the only key."""
    customer = get_object_or_404(Customer.objects.select_related('shop'), token=token)
    profile = profile_of(customer.shop)
    shop_name = customer.shop_display_name
    balance = customer.balance

    upi_id = profile.upi_id if profile else ''
    upi_link = ''
    if upi_id and balance > 0:
        params = urlencode({
            'pa': upi_id, 'pn': shop_name, 'am': f'{balance:.2f}',
            'cu': 'INR', 'tn': 'Udhaar payment',
        }, quote_via=quote, safe='@')
        upi_link = f'upi://pay?{params}'

    today = timezone.localdate()
    return render(request, 'ledger/pay_page.html', {
        'customer': customer, 'shop_name': shop_name, 'balance': balance,
        'upi_id': upi_id, 'upi_link': upi_link,
        'entries': customer.transactions.all()[:10],
        'promise': customer.pending_promise,
        'today': today.isoformat(),
        'max_date': (today + timedelta(days=30)).isoformat(),
    })


@require_POST
def make_promise(request, token):
    """Public: a customer tells the shop when they will pay."""
    customer = get_object_or_404(Customer, token=token)
    try:
        promised = date.fromisoformat(request.POST.get('date', ''))
    except ValueError:
        messages.error(request, 'Please pick a valid date.')
        return redirect('pay_page', token=token)

    today = timezone.localdate()
    if customer.balance <= 0:
        messages.info(request, 'Nothing is pending on your account.')
    elif not (today <= promised <= today + timedelta(days=30)):
        messages.error(request, 'Please pick a date within the next 30 days.')
    else:
        Promise.objects.create(customer=customer, promised_date=promised)
        messages.success(
            request,
            f'Thank you! {customer.shop_display_name} knows you will pay by {promised:%d %b}.')
    return redirect('pay_page', token=token)

PAY_WORDS = {'paid', 'pay', 'payment', 'received', 'recd', 'mila', 'mile', 'diye',
             'diya', 'jama', 'जमा', 'मिला', 'मिले', 'दिया', 'दिये', 'मिळाले', 'मिळाला', 'दिले'}


def _entry(customer, kind, amount, note, when, fallback_name='', uncertain=False):
    return {
        'customer_id': customer.pk if customer else None,
        'customer': customer.name if customer else fallback_name,
        'kind': kind,
        'amount': str(Decimal(amount).quantize(Decimal('0.01'))),
        'note': (note or '')[:200],
        'date': when.isoformat(),
        'uncertain': uncertain,
    }


def _find_customer(user, name):
    matches = list(Customer.objects.filter(shop=user, name__icontains=name))
    exact = [c for c in matches if c.name.lower() == name.lower()]
    if len(exact) == 1:
        return exact[0], None
    if not matches:
        return None, f'No customer matches "{name}". Add them first.'
    if len(matches) > 1:
        names = ', '.join(c.name for c in matches[:4])
        return None, f'"{name}" matches several customers ({names}). Type more of the name.'
    return matches[0], None


def _basic_parse(user, text):
    """The simple rule-based parser. Used when AI is off or fails."""
    m = re.search(r'\d[\d,]*(?:\.\d+)?', text)
    if not m:
        return [], 'Include an amount, for example: Ramesh 250 sugar'
    try:
        amount = Decimal(m.group().replace(',', ''))
    except InvalidOperation:
        amount = Decimal('0')
    if amount <= 0:
        return [], 'The amount must be more than zero.'

    before = re.findall(r'\S+', text[:m.start()])
    after = re.findall(r'\S+', text[m.end():])
    is_payment = any(w.lower() in PAY_WORDS for w in before + after)
    name = ' '.join(w for w in before if w.lower() not in PAY_WORDS).strip()
    note = ' '.join(w for w in after if w.lower() not in PAY_WORDS).strip()
    if not name:
        return [], 'Start with the customer name, for example: Ramesh 250 sugar'

    customer, error = _find_customer(user, name)
    if error:
        return [], error
    kind = 'payment' if is_payment else 'credit'
    return [_entry(customer, kind, amount, note, timezone.localdate())], None


def _validate_ai_entries(user, raw, limit=10):
    """Never trust model output: check every field before it goes near the ledger."""
    today = timezone.localdate()
    by_name = {c.name.lower(): c for c in Customer.objects.filter(shop=user)}
    out = []
    for e in raw[:limit]:
        if not isinstance(e, dict):
            continue
        try:
            amount = Decimal(str(e.get('amount')))
        except (InvalidOperation, ValueError):
            continue
        if not (Decimal('0') < amount <= Decimal('10000000')):
            continue
        kind = e.get('kind')
        if kind not in ('credit', 'payment'):
            continue
        try:
            when = date.fromisoformat(str(e.get('date')))
        except ValueError:
            when = today
        if when > today or when < today - timedelta(days=3650):
            when = today
        name = str(e.get('customer') or '').strip()[:100]
        customer = by_name.get(name.lower())
        out.append(_entry(customer, kind, amount, str(e.get('note') or ''), when,
                          fallback_name=name or 'Unknown',
                          uncertain=bool(e.get('uncertain'))))
    return out


def parse_quick_text(user, text):
    """Returns (entries, source, error). Tries AI first, then the basic parser."""
    names = list(Customer.objects.filter(shop=user).values_list('name', flat=True))
    if settings.GEMINI_API_KEY and names:
        try:
            entries = _validate_ai_entries(user, ai.parse_entries(text, names, timezone.localdate()))
            if entries:
                return entries, 'ai', None
        except Exception:
            logger.exception('AI quick entry failed, using basic parser')
    entries, error = _basic_parse(user, text)
    return entries, 'basic', error


@login_required
@require_POST
def quick_entry(request):
    text = request.POST.get('text', '').strip()[:300]
    if not text:
        return redirect('customer_list')
    entries, source, error = parse_quick_text(request.user, text)
    if not entries:
        messages.error(request, error or "Couldn't understand that. Try: Ramesh 250 sugar")
        return redirect('customer_list')
    request.session['pending_entries'] = entries
    request.session['pending_source'] = source
    request.session['pending_text'] = text
    return redirect('quick_confirm')


@login_required
def quick_confirm(request):
    entries = request.session.get('pending_entries') or []
    if not entries:
        return redirect('customer_list')
    source = request.session.get('pending_source')
    usable = [e for e in entries if e.get('customer_id')]

    if request.method == 'POST':
        create_missing = source == 'photo' and request.POST.get('create_missing') == '1'
        customers = {c.pk: c for c in Customer.objects.filter(
            shop=request.user, pk__in=[e['customer_id'] for e in usable])}
        created, saved = {}, 0
        for e in entries:
            customer = customers.get(e.get('customer_id'))
            if not customer and create_missing:
                name = (e.get('customer') or '').strip()
                if name and name != 'Unknown':
                    key = name.lower()
                    customer = (created.get(key)
                                or Customer.objects.filter(shop=request.user, name__iexact=name).first()
                                or Customer.objects.create(shop=request.user, name=name[:100]))
                    created[key] = customer
            if not customer:
                continue
            txn = Transaction.objects.create(
                customer=customer, kind=e['kind'], amount=Decimal(e['amount']),
                note=e['note'], date=date.fromisoformat(e['date']))
            _warn_if_over_limit(request, customer, txn)
            saved += 1
        for key in ('pending_entries', 'pending_source', 'pending_text'):
            request.session.pop(key, None)
        extra = f' {len(created)} new customer(s) created.' if created else ''
        messages.success(request, f'{saved} entr{"y" if saved == 1 else "ies"} saved.{extra}')
        return redirect('customer_list')

    unmatched = len(entries) - len(usable)
    return render(request, 'ledger/quick_confirm.html', {
        'entries': entries,
        'valid_count': len(usable),
        'unmatched_count': unmatched,
        'can_save': bool(usable) or (source == 'photo' and unmatched > 0),
        'source': source,
        'original': request.session.get('pending_text', ''),
    })

MAX_PHOTO_BYTES = 8 * 1024 * 1024
PHOTO_TYPES = {'image/jpeg', 'image/png', 'image/webp'}


@login_required
@require_POST
def import_photo(request):
    if not settings.GEMINI_API_KEY:
        messages.error(request, 'Photo import needs the AI key to be configured.')
        return redirect('customer_list')
    photo = request.FILES.get('photo')
    if not photo or photo.content_type not in PHOTO_TYPES or photo.size > MAX_PHOTO_BYTES:
        messages.error(request, 'Upload a JPG, PNG or WebP photo under 8 MB.')
        return redirect('customer_list')

    names = list(Customer.objects.filter(shop=request.user).values_list('name', flat=True))
    try:
        raw = ai.parse_image(photo.read(), photo.content_type, names, timezone.localdate())
        entries = _validate_ai_entries(request.user, raw, limit=40)
    except Exception:
        logger.exception('photo import failed')
        messages.error(request, "Couldn't read that page. Try a clearer, well-lit photo.")
        return redirect('customer_list')
    if not entries:
        messages.error(request, 'No entries found on that page. Try a closer, straighter photo.')
        return redirect('customer_list')

    request.session['pending_entries'] = entries
    request.session['pending_source'] = 'photo'
    request.session['pending_text'] = 'photo of your khata page'
    return redirect('quick_confirm')


@login_required
def assistant_page(request):
    return render(request, 'ledger/assistant.html', {
        'suggestions': [
            'Who should I chase this week?',
            'How much did I collect this month?',
            'Which promises were broken?',
            'Kitna udhaar baaki hai?',
        ],
    })


@login_required
@require_POST
def assistant_ask(request):
    if not settings.GEMINI_API_KEY:
        return JsonResponse({'answer': 'The AI assistant is not set up yet (missing API key).'}, status=503)
    try:
        payload = json.loads(request.body)
        question = str(payload.get('question', '')).strip()[:500]
        history = payload.get('history', [])
        if not isinstance(history, list):
            history = []
    except (ValueError, AttributeError):
        return JsonResponse({'answer': 'Bad request.'}, status=400)
    if not question:
        return JsonResponse({'answer': 'Ask me something about your ledger.'}, status=400)

    key = f'ask:{request.user.pk}'                      # 20 questions per hour per shop
    cache.add(key, 0, 3600)
    if cache.incr(key) > 20:
        return JsonResponse({'answer': 'You have reached the hourly limit. Please try again later.'},
                            status=429)
    try:
        answer = ai.ask_assistant(question, history, build_tools(request.user), timezone.localdate())
    except Exception:
        logger.exception('assistant failed')
        return JsonResponse({'answer': "Sorry, I couldn't answer that right now. Please try again."},
                            status=502)
    return JsonResponse({'answer': answer or "I couldn't find an answer to that."})