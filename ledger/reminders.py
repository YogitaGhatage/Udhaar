from decimal import Decimal

GENTLE_UNTIL_DAYS = 14

MESSAGES = {
    'en': {
        'gentle': "Hello {name}, hope you're doing well! A small reminder from {shop}: ₹{amount} is pending on your account. You can check and pay here: {link}",
        'firm': "Hello {name}, ₹{amount} has been pending at {shop} for {days} days. Kindly clear it at the earliest. Details and payment: {link}",
    },
    'hi': {
        'gentle': "नमस्ते {name} जी, {shop} की ओर से एक छोटा सा रिमाइंडर: आपके खाते में ₹{amount} बकाया है। सुविधा अनुसार यहाँ देखें और भुगतान करें: {link}",
        'firm': "नमस्ते {name} जी, {shop} में आपका ₹{amount} पिछले {days} दिनों से बकाया है। कृपया जल्द से जल्द भुगतान करें: {link}",
    },
    'mr': {
        'gentle': "नमस्कार {name}, {shop} कडून एक छोटीशी आठवण: तुमच्या खात्यात ₹{amount} बाकी आहे. सोयीनुसार इथे पाहा आणि पेमेंट करा: {link}",
        'firm': "नमस्कार {name}, {shop} कडे तुमचे ₹{amount} गेल्या {days} दिवसांपासून बाकी आहे. कृपया लवकरात लवकर पेमेंट करा: {link}",
    },
}


def build_message(lang, name, shop, amount, days, link):
    tone = 'gentle' if days <= GENTLE_UNTIL_DAYS else 'firm'
    template = MESSAGES.get(lang, MESSAGES['en'])[tone]
    amount = Decimal(amount)
    amt = f'{amount:,.0f}' if amount == amount.to_integral_value() else f'{amount:,.2f}'
    return template.format(name=name, shop=shop, amount=amt, days=days, link=link).strip()