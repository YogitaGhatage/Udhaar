
from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from rest_framework.test import APITestCase

from .models import Customer, ShopProfile, Transaction, Promise
from .scoring import analyse
from django.core.files.uploadedfile import SimpleUploadedFile
from .assistant import build_tools


class LedgerTests(TestCase):

    def setUp(self):
        self.a = User.objects.create_user(
            'shop_a', password='x12345pass'
        )
        self.b = User.objects.create_user(
            'shop_b', password='x12345pass'
        )
        self.cust = Customer.objects.create(
            shop=self.a, name='Ramesh', phone='9876543210'
        )

    def test_balance_is_credit_minus_payments(self):
        Transaction.objects.create(
            customer=self.cust, kind='credit', amount=500
        )
        Transaction.objects.create(
            customer=self.cust, kind='payment', amount=200
        )
        self.assertEqual(self.cust.balance, Decimal('300'))

    def test_shop_cannot_see_another_shops_customer(self):
        self.client.login(username='shop_b', password='x12345pass')
        r = self.client.get(
            reverse('customer_detail', args=[self.cust.pk])
        )
        self.assertEqual(r.status_code, 404)

    def test_whatsapp_link_uses_india_code_and_amount(self):
        Transaction.objects.create(
            customer=self.cust, kind='credit', amount=500
        )
        link = self.cust.whatsapp_link
        self.assertTrue(
            link.startswith('https://wa.me/919876543210?text=')
        )
        self.assertIn('500', link)

    def test_cannot_edit_or_delete_other_shops_entry(self):
        txn = Transaction.objects.create(
            customer=self.cust, kind='credit', amount=100
        )
        self.client.login(username='shop_b', password='x12345pass')

        r1 = self.client.get(
            reverse('transaction_edit', args=[txn.pk])
        )
        r2 = self.client.post(
            reverse('transaction_delete', args=[txn.pk])
        )

        self.assertEqual(r1.status_code, 404)
        self.assertEqual(r2.status_code, 404)
        self.assertTrue(
            Transaction.objects.filter(pk=txn.pk).exists()
        )

    def test_delete_requires_post(self):
        txn = Transaction.objects.create(
            customer=self.cust, kind='credit', amount=100
        )
        self.client.login(username='shop_a', password='x12345pass')

        r = self.client.get(
            reverse('transaction_delete', args=[txn.pk])
        )

        self.assertEqual(r.status_code, 405)
        self.assertTrue(
            Transaction.objects.filter(pk=txn.pk).exists()
        )

    def test_search_filters_customers(self):
        Customer.objects.create(
            shop=self.a,
            name='Suresh',
            phone='9000000000'
        )

        self.client.login(
            username='shop_a',
            password='x12345pass'
        )

        r = self.client.get(
            reverse('customer_list'),
            {'q': 'sures'}
        )

        self.assertEqual(r.status_code, 200)

        # customers is a list, so get each customer's name directly.
        customer_names = [
            customer.name for customer in r.context['customers']
        ]

        self.assertEqual(customer_names, ['Suresh'])


class ApiTests(APITestCase):

    def setUp(self):
        self.a = User.objects.create_user(
            'shop_a', password='x12345pass'
        )
        self.b = User.objects.create_user(
            'shop_b', password='x12345pass'
        )
        self.cust_a = Customer.objects.create(
            shop=self.a, name='Ramesh', phone='9876543210'
        )
        self.cust_b = Customer.objects.create(
            shop=self.b, name='Other', phone='9000000001'
        )

    def test_requires_login(self):
        self.assertEqual(
            self.client.get('/api/customers/').status_code, 403
        )

    def test_list_returns_only_own_customers(self):
        self.client.login(username='shop_a', password='x12345pass')

        r = self.client.get('/api/customers/')
        names = [c['name'] for c in r.json()['results']]

        self.assertEqual(names, ['Ramesh'])

    def test_cannot_read_other_shops_customer(self):
        self.client.login(username='shop_a', password='x12345pass')

        r = self.client.get(
            f'/api/customers/{self.cust_b.pk}/'
        )

        self.assertEqual(r.status_code, 404)

    def test_cannot_add_entry_to_other_shops_customer(self):
        self.client.login(username='shop_a', password='x12345pass')

        r = self.client.post('/api/transactions/', {
            'customer': self.cust_b.pk,
            'kind': 'credit',
            'amount': '100.00',
            'date': '2026-12-19'
        })

        self.assertEqual(r.status_code, 400)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_create_entry_updates_balance(self):
        self.client.login(username='shop_a', password='x12345pass')

        self.client.post('/api/transactions/', {
            'customer': self.cust_a.pk,
            'kind': 'credit',
            'amount': '500.00',
            'date': '2026-12-19'
        })

        r = self.client.get(
            f'/api/customers/{self.cust_a.pk}/'
        )

        self.assertEqual(r.json()['balance'], '500.00')

    def test_rejects_negative_amount(self):
        self.client.login(username='shop_a', password='x12345pass')

        r = self.client.post('/api/transactions/', {
            'customer': self.cust_a.pk,
            'kind': 'credit',
            'amount': '-5',
            'date': '2026-12-19'
        })

        self.assertEqual(r.status_code, 400)


class PayPageAndReminderTests(TestCase):

    def setUp(self):
        self.a = User.objects.create_user(
            'shop_a', password='x12345pass'
        )
        ShopProfile.objects.create(
            user=self.a,
            shop_name='Sharma Kirana',
            upi_id='sharma@okaxis',
            language='en'
        )
        self.c = Customer.objects.create(
            shop=self.a, name='Ramesh', phone='9876543210'
        )
        Transaction.objects.create(
            customer=self.c, kind='credit', amount=500
        )

    def test_pay_page_is_public_and_has_upi_link(self):
        r = self.client.get(
            reverse('pay_page', args=[self.c.token])
        )

        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Sharma Kirana')
        self.assertContains(r, 'upi://pay?pa=sharma@okaxis')
        self.assertContains(r, '500')

    def test_unknown_token_is_404(self):
        r = self.client.get(
            reverse('pay_page', args=['not-a-real-token'])
        )
        self.assertEqual(r.status_code, 404)

    def test_customer_language_overrides_shop_default(self):
        self.c.language = 'hi'
        self.c.save()

        self.assertIn('नमस्ते', self.c.reminder_message)

    def test_tone_turns_firm_after_two_weeks(self):
        Transaction.objects.update(
            date=timezone.localdate() - timedelta(days=30)
        )

        self.assertIn('30 days', self.c.reminder_message)


@override_settings(GEMINI_API_KEY='')
class FeatureTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            'shop_f', password='x12345pass'
        )
        self.ramesh = Customer.objects.create(
            shop=self.user, name='Ramesh'
        )
        self.today = timezone.localdate()

    def _txn(self, cust, kind, amt, days_ago, note=''):
        return Transaction.objects.create(
            customer=cust,
            kind=kind,
            amount=amt,
            note=note,
            date=self.today - timedelta(days=days_ago)
        )

    def _quick(self, text):
        self.client.login(
            username='shop_f', password='x12345pass'
        )
        self.client.post(
            reverse('quick_entry'), {'text': text}
        )
        return self.client.post(reverse('quick_confirm'))

    def test_fast_payer_is_reliable(self):
        self._txn(self.ramesh, 'credit', 100, 20)
        self._txn(self.ramesh, 'payment', 100, 18)
        self._txn(self.ramesh, 'credit', 100, 10)
        self._txn(self.ramesh, 'payment', 100, 8)

        self.assertEqual(
            self.ramesh.trust['label'], 'Reliable'
        )

    def test_old_unpaid_credit_is_risky(self):
        self._txn(self.ramesh, 'credit', 500, 60)
        self._txn(self.ramesh, 'credit', 500, 50)

        self.assertEqual(
            self.ramesh.trust['label'], 'Risky'
        )

    def test_single_credit_is_new(self):
        self._txn(self.ramesh, 'credit', 100, 5)

        self.assertEqual(
            self.ramesh.trust['label'], 'New'
        )

    def test_quick_entry_credit_and_payment(self):
        self._quick('ramesh 250 sugar')
        self._quick('ramesh paid 100')

        self.assertEqual(
            self.ramesh.balance, Decimal('150')
        )
        self.assertTrue(
            Transaction.objects.filter(
                note='sugar', kind='credit'
            ).exists()
        )

    def test_quick_entry_prefers_exact_name(self):
        Customer.objects.create(
            shop=self.user, name='Ramesh Kumar'
        )
        self._quick('ramesh 50')

        self.assertEqual(
            self.ramesh.transactions.count(), 1
        )

    @override_settings(GEMINI_API_KEY='test-key')
    def test_ai_entries_need_confirmation_and_bad_ones_are_skipped(self):
        fake = [
            {
                'customer': 'Ramesh',
                'kind': 'payment',
                'amount': 200,
                'note': '',
                'date': self.today.isoformat()
            },
            {
                'customer': 'Nobody',
                'kind': 'credit',
                'amount': 50,
                'note': 'x',
                'date': self.today.isoformat()
            },
            {
                'customer': 'Ramesh',
                'kind': 'credit',
                'amount': -5,
                'note': '',
                'date': self.today.isoformat()
            },
        ]

        self.client.login(
            username='shop_f', password='x12345pass'
        )

        with patch(
            'ledger.views.ai.parse_entries',
            return_value=fake
        ):
            r = self.client.post(
                reverse('quick_entry'),
                {'text': 'रमेश ने 200 दिए'},
                follow=True
            )

        self.assertContains(r, 'Check before saving')
        self.assertEqual(
            Transaction.objects.count(), 0
        )

        self.client.post(reverse('quick_confirm'))

        self.assertEqual(
            Transaction.objects.count(), 1
        )

    def test_ai_failure_falls_back_to_basic_parser(self):
        with override_settings(GEMINI_API_KEY='k'), \
             patch(
                 'ledger.views.ai.parse_entries',
                 side_effect=RuntimeError('boom')
             ):
            self._quick('ramesh 75 rice')

        self.assertEqual(
            self.ramesh.balance, Decimal('75')
        )

    def test_credit_limit_warning(self):
        self.ramesh.credit_limit = Decimal('100')
        self.ramesh.save()

        self.client.login(
            username='shop_f', password='x12345pass'
        )

        r = self.client.post(
            reverse('customer_detail', args=[self.ramesh.pk]),
            {
                'kind': 'credit',
                'amount': '500',
                'date': self.today.isoformat()
            },
            follow=True
        )

        self.assertContains(r, 'above the')

    def test_customer_can_promise_a_date(self):
        self._txn(self.ramesh, 'credit', 100, 5)
        tomorrow = self.today + timedelta(days=1)

        self.client.post(
            reverse('make_promise', args=[self.ramesh.token]),
            {'date': tomorrow.isoformat()}
        )

        self.assertEqual(Promise.objects.count(), 1)

    def test_promise_in_the_past_is_rejected(self):
        self._txn(self.ramesh, 'credit', 100, 5)
        yesterday = self.today - timedelta(days=1)

        self.client.post(
            reverse('make_promise', args=[self.ramesh.token]),
            {'date': yesterday.isoformat()}
        )

        self.assertEqual(Promise.objects.count(), 0)

    def test_missed_promise_is_broken(self):
        self._txn(self.ramesh, 'credit', 100, 5)

        p = Promise.objects.create(
            customer=self.ramesh,
            promised_date=self.today - timedelta(days=1)
        )

        self.assertEqual(p.status, 'broken')

class AssistantTests(TestCase):
    def setUp(self):
        self.a = User.objects.create_user('shop_a2', password='x12345pass')
        self.b = User.objects.create_user('shop_b2', password='x12345pass')
        ca = Customer.objects.create(shop=self.a, name='Ramesh')
        cb = Customer.objects.create(shop=self.b, name='Secret')
        self.today = timezone.localdate()
        Transaction.objects.create(customer=ca, kind='credit', amount=500, date=self.today)
        Transaction.objects.create(customer=ca, kind='payment', amount=200, date=self.today)
        Transaction.objects.create(customer=cb, kind='credit', amount=900, date=self.today)

    def tool(self, user, name):
        return {f.__name__: f for f in build_tools(user)}[name]

    def test_tools_are_locked_to_the_shop(self):
        debtors = self.tool(self.a, 'list_debtors')()['debtors']
        self.assertEqual([d['name'] for d in debtors], ['Ramesh'])
        self.assertIn('error', self.tool(self.a, 'customer_details')('Secret'))
        self.assertEqual(self.tool(self.a, 'shop_overview')()['total_outstanding'], 300.0)

    def test_ledger_totals(self):
        iso = self.today.isoformat()
        t = self.tool(self.a, 'ledger_totals')(iso, iso)
        self.assertEqual((t['credit_given'], t['payments_received']), (500.0, 200.0))

    def test_bad_dates_return_an_error_not_a_crash(self):
        self.assertIn('error', self.tool(self.a, 'ledger_totals')('nope', '2026-01-01'))

    @override_settings(GEMINI_API_KEY='k')
    def test_ask_endpoint_returns_the_model_answer(self):
        self.client.login(username='shop_a2', password='x12345pass')
        with patch('ledger.views.ai.ask_assistant', return_value='Chase Ramesh first.'):
            r = self.client.post(reverse('assistant_ask'), data='{"question": "who?"}',
                                 content_type='application/json')
        self.assertEqual(r.json()['answer'], 'Chase Ramesh first.')

    def test_ask_endpoint_requires_login(self):
        r = self.client.post(reverse('assistant_ask'), data='{}',
                             content_type='application/json')
        self.assertEqual(r.status_code, 302)


@override_settings(GEMINI_API_KEY='k')
class PhotoImportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('shop_p', password='x12345pass')
        self.client.login(username='shop_p', password='x12345pass')
        self.today = timezone.localdate()

    def _upload(self, content_type='image/jpeg'):
        return SimpleUploadedFile('page.jpg', b'fakeimage', content_type=content_type)

    def test_nothing_is_saved_until_confirmed_then_customers_are_created(self):
        fake = [{'customer': 'Mohan', 'kind': 'credit', 'amount': 120, 'note': 'dal',
                 'date': self.today.isoformat(), 'uncertain': True}]
        with patch('ledger.views.ai.parse_image', return_value=fake):
            r = self.client.post(reverse('import_photo'), {'photo': self._upload()}, follow=True)
        self.assertContains(r, 'Mohan')
        self.assertContains(r, 'double-check')
        self.assertEqual(Customer.objects.count(), 0)
        self.client.post(reverse('quick_confirm'), {'create_missing': '1'})
        self.assertEqual(Customer.objects.get().name, 'Mohan')
        self.assertEqual(Transaction.objects.count(), 1)

    def test_rejects_non_image_uploads(self):
        r = self.client.post(reverse('import_photo'),
                             {'photo': self._upload('text/plain')}, follow=True)
        self.assertContains(r, 'Upload a JPG')
