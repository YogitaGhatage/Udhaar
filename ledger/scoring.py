from collections import deque
from decimal import Decimal

from django.utils import timezone


def analyse(transactions, today=None):
    """Match payments to the oldest credit first (FIFO) and score the customer."""
    today = today or timezone.localdate()
    ordered = sorted(transactions, key=lambda t: (t.date, t.id))

    open_credits = deque()           # each item: [credit date, amount still unpaid]
    delays = []                      # days taken to fully clear each credit
    credit_total = paid_total = Decimal('0')
    credit_count = 0

    for t in ordered:
        if t.kind == 'credit':
            credit_total += t.amount
            credit_count += 1
            open_credits.append([t.date, t.amount])
        else:
            paid_total += t.amount
            left = t.amount
            while left > 0 and open_credits:
                used = min(left, open_credits[0][1])
                open_credits[0][1] -= used
                left -= used
                if open_credits[0][1] == 0:
                    delays.append((t.date - open_credits[0][0]).days)
                    open_credits.popleft()

    oldest_days = (today - open_credits[0][0]).days if open_credits else 0
    avg_delay = sum(delays) / len(delays) if delays else None

    result = {'score': None, 'label': 'New', 'css': 'secondary',
              'avg_delay': avg_delay, 'oldest_days': oldest_days}
    if credit_count < 2:             # too little history to judge
        return result

    ratio = min(float(paid_total / credit_total), 1.0) if credit_total else 1.0
    speed = 15 if avg_delay is None else 30 * max(0, 1 - avg_delay / 30)
    overdue = 30 * max(0, 1 - oldest_days / 45)
    score = round(ratio * 40 + speed + overdue)

    result['score'] = score
    if score >= 75:
        result.update(label='Reliable', css='success')
    elif score >= 50:
        result.update(label='Watch', css='warning')
    else:
        result.update(label='Risky', css='danger')
    return result