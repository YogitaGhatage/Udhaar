📒 Udhaar: Digital Credit Ledger for Small Shops

Small shops lose money not because they can't record udhaar, but because they can't tell who is safe to give credit to, who to chase, and how to ask without it feeling awkward. Udhaar replaces the paper khata with a ledger that scores customers, reminds them politely in their own language, lets them pay by UPI, and understands plain Hindi, Marathi or English.

Live demo: <!-- TODO: add your Render link once deployed, e.g. https://udhaar.onrender.com -->
Built with: Python · Django · Django REST Framework · PostgreSQL · Gemini API · Bootstrap

Screenshots

<img width="1917" height="1026" alt="image" src="https://github.com/user-attachments/assets/14796f53-565c-4e9f-84d5-8c9abe57ee14" />

<img width="1917" height="1027" alt="image" src="https://github.com/user-attachments/assets/7fd4413c-63fa-422d-82e7-862d0e807103" />

<img width="1917" height="1030" alt="image" src="https://github.com/user-attachments/assets/2741db32-f9ef-4ff2-96cb-2bf8544d8479" />

<img width="1917" height="1027" alt="image" src="https://github.com/user-attachments/assets/69cc5e82-6a79-4622-9071-09a540d8f7d3" />

<img width="1917" height="1031" alt="image" src="https://github.com/user-attachments/assets/9dd71066-43a1-404b-af7d-c2793a6261b3" />

<img width="1917" height="1027" alt="image" src="https://github.com/user-attachments/assets/4a743c1e-b070-4813-90b8-89937697bd29" />

<!-- TODO: take these screenshots and put them in docs/screenshots/. Use demo data, never real customers. -->
The problem

Lakhs of kirana, tailor and neighbourhood shops still run on a paper notebook:

Entries get lost or disputed ("I never took that").
Reminding a regular customer feels awkward, so dues pile up.
The shopkeeper has no way to see who usually pays on time and who doesn't.
Years of existing udhaar are stuck on paper, which makes switching to an app painful.
Typing into an app at a busy counter is slow.
What Udhaar does
Core ledger
Multi-shop accounts. Each shop sees only its own customers and entries.
Customers, credit given, payments received. Balances are always calculated, never stored, so they can't drift out of sync.
Dashboard: total outstanding, collected this month, overdue customers, top debtors, search.
Edit and delete with confirmation, plus a printable statement with a running balance.
REST API (Django REST Framework) with the same per-shop isolation.
Getting paid
WhatsApp reminders in English, Hindi or Marathi (set per customer). The tone is gentle for recent dues and firmer after 14 days.
Customer pay page. Every customer gets a private, unguessable link showing their balance and recent entries, with a UPI "Pay" button and QR code. This cuts down "I don't remember that" arguments.
Promise to pay. The customer picks a date on their pay page. The shopkeeper sees pending and broken promises on the dashboard, and the Remind button is hidden while a promise is pending, so nobody gets nagged twice.
Knowing who to trust
Udhaar Score (0–100). A transparent, rule-based score (see below) labels customers Reliable, Watch, Risky or New.
Credit limits. Set a limit per customer and get a warning when new credit goes past it.
AI features (Gemini)
Smart quick entry. Type or speak Ramesh ne 200 diye aur Suresh ko 500 ka saaman diya and it becomes two structured entries. It works across English, Hindi, Marathi and Hinglish, tolerates spelling mistakes, and maps Devanagari names to the English names in your list.
Scan your paper khata. Photograph a notebook page. Gemini reads the handwriting, works out credit versus payment columns, flags rows it is unsure about, and can create customers that don't exist yet.
Ask Udhaar. An assistant that answers questions like "Who should I chase this week?", "Kitna collect hua is mahine?" or "Tell me about Ramesh" using tool calling.
How the AI is kept safe and reliable
Risk	Design decision
Hallucinated amounts or names	The model only proposes. Output is validated (customer must exist, amount in a sane range, no future dates) and a person confirms before anything is saved.
AI reading another shop's data	The assistant has six read-only tools, each locked to the logged-in shop. It cannot write SQL and cannot change data.
Prompt injection via stored text	Tool results are treated as data, not instructions. Replies are rendered with textContent, so they can never run as HTML.
API down or quota exhausted	Quick entry falls back to a rule-based parser. The app never depends on AI to work.
Abuse and cost	Assistant is rate-limited (20 questions per hour per shop). Uploads are limited to JPG, PNG or WebP under 8 MB.

Tools the assistant can call: shop_overview, list_debtors, customer_details, ledger_totals, overdue_customers, promises_to_watch.

How the Udhaar Score works

It is deliberately not machine learning. It must be explainable to a shopkeeper.

Payments are matched to the oldest unpaid credit first (FIFO).
From that we measure how many days credits took to clear, and the age of the oldest credit still unpaid.
Score = 40% repayment ratio + 30% payment speed + 30% age of the oldest unpaid credit.
Component	Full marks	Zero marks
Repayment ratio (paid ÷ credit given)	everything paid	nothing paid
Payment speed (average days to clear a credit)	paid same day	30+ days (15 if nothing cleared yet)
Oldest unpaid credit	none outstanding	45+ days old

Labels: 75+ Reliable · 50–74 Watch · below 50 Risky · fewer than 2 credits means New.

Tech stack
Layer	Technology
Backend	Python, Django, Django REST Framework
Database	SQLite (development), PostgreSQL (production)
AI	Google Gemini API (google-genai): structured JSON output, vision, function calling
Frontend	Django templates, Bootstrap 5, vanilla JavaScript, Web Speech API
Testing	Django TestCase and DRF APITestCase, with the Gemini API mocked
Project structure
config/                 Django project settings and root URLs
ledger/
  models.py             Customer, Transaction, Promise, ShopProfile
  views.py              Dashboard, entries, pay page, quick entry, photo import, assistant endpoints
  api_views.py          DRF viewsets (per-shop querysets)
  serializers.py        DRF serializers with ownership validation
  scoring.py            FIFO-based Udhaar Score
  reminders.py          Multilingual reminder templates with tone selection
  ai.py                 Gemini calls: text parsing, image parsing, tool-calling assistant
  assistant.py          Read-only, shop-scoped tools exposed to the assistant
  tests.py              Automated tests
templates/              Pages (landing, dashboard, customer, pay page, assistant, ...)
static/css/app.css      Styling
Getting started
bash
git clone https://github.com/<your-username>/udhaar.git
cd udhaar

python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

Create a .env file in the project root:

GEMINI_API_KEY=your-free-key-from-aistudio.google.com
GEMINI_MODEL=gemini-2.5-flash
SITE_URL=http://127.0.0.1:8000
Variable	Purpose
GEMINI_API_KEY	Enables the AI features. Without it the app still works, and quick entry uses the rule-based parser.
GEMINI_MODEL	Optional. Any Gemini Flash model your key can use.
SITE_URL	Base URL used to build customers' pay links and WhatsApp messages.
bash
python manage.py migrate
python manage.py runserver

Open http://127.0.0.1:8000, sign up as a shop, add a customer and try Quick entry.

Run the tests
bash
python manage.py test ledger -v 2

The tests cover balance calculation, per-shop data isolation (HTML views, API and AI tools), the score, promises, credit limits, quick entry, photo import and the assistant. The Gemini API is mocked, so no key or network is needed.

REST API

Authentication: session or HTTP Basic. Every endpoint returns only the logged-in shop's data.

Method	Endpoint	Description
GET, POST	/api/customers/	List (paginated) or create customers
GET, PUT, PATCH, DELETE	/api/customers/{id}/	Retrieve, update or delete a customer (includes calculated balance)
GET	/api/customers/{id}/transactions/	A customer's entries
GET, POST	/api/transactions/	List or create entries
GET, PUT, PATCH, DELETE	/api/transactions/{id}/	Retrieve, update or delete an entry
bash
curl -u shopname:password http://127.0.0.1:8000/api/customers/
Security and privacy notes
Every query is filtered by the logged-in shop. This is tested for the web views, the API and the AI tools. The API also rejects creating an entry under another shop's customer.
Customer pay pages use long random tokens and are marked noindex.
Destructive actions accept POST only and are CSRF-protected.
What is sent to Gemini:
Quick entry: the text you typed and your customer names.
Photo import: the photo and your customer names.
Ask Udhaar: your question plus the tool results needed to answer it (customer names, balances, recent entry notes).
Phone numbers are never sent.
Honest limitations
UPI payments are not verified. Money goes straight to the shop's UPI ID, and the shopkeeper records the payment. Udhaar never touches money.
WhatsApp reminders use click-to-chat links (the shopkeeper taps Send) and not the paid WhatsApp Business API.
The Udhaar Score is a simple heuristic, not a credit bureau score. It needs a few credits of history to say anything.
Handwriting recognition depends on photo quality. That is why every row is reviewed before saving.
Hindi and Marathi reminder wording should be reviewed by native speakers before real-world use.
Roadmap
[ ] Token or JWT authentication for the API
[ ] Mobile-first PWA with offline entry
[ ] Scheduled automatic reminders (Celery)
[ ] Evaluation set to measure the assistant's and photo import's accuracy
[ ] Export to Excel and PDF reports
