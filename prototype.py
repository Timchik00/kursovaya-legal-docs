import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from docx import Document
from collections import defaultdict

DATE = r"\d{2}\.\d{2}\.\d{4}"
ORG = r'ООО «[^«»\n]+»'
RULES = {
    "customer": rf"Заказчик — ({ORG})",
    "provider": rf"Исполнитель — ({ORG})",
    "service": r"Провести две консультации по ([а-яё -]+), по (\d+) минут каждая",
    "plan": rf"Даты встреч — ({DATE}) и ({DATE})",
    "price": r"Общая цена — (\d[\d ]*) рублей",
    "payment": r"Оплатить в течение (\d+) (?:(рабочих|календарных) )?дней после подписания акта обеими сторонами",
    "fact": rf"Обе встречи по ([а-яё -]+) прошли ({DATE}) и ({DATE}), по (\d+) минут каждая",
    "accepted": r"(Заказчик принял обе консультации без замечаний)",
    "act_date": rf"Дата акта — ({DATE})",
}
BASE = ["Заказчик — ООО «Маяк».", "Исполнитель — ООО «Регистр».",
        "Провести две консультации по настройке каталога, по 90 минут каждая.",
        "Даты встреч — 12.11.2026 и 19.11.2026.", "Общая цена — 48 000 рублей.",
        "Оплатить в течение 5 рабочих дней после подписания акта обеими сторонами."]
REPORT = ["Обе встречи по настройке каталога прошли 12.11.2026 и 19.11.2026, по 90 минут каждая.",
          "Заказчик принял обе консультации без замечаний.", "Дата акта — 20.11.2026."]

def extract(text):
    values = defaultdict(list)
    unknown = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        for field, pattern in RULES.items():
            match = re.fullmatch(pattern, sentence.removesuffix("."), re.IGNORECASE)
            if match:
                value = match.groups()
                if field == "price":
                    value = (int(value[0].replace(" ", "")),)
                values[field].append((value, sentence))
                break
        else:
            unknown.append(sentence)
    return values, unknown

def date(value):
    return datetime.strptime(value, "%d.%m.%Y").date()

def validate(text, kind, strict=True):
    values, unknown = extract(text)
    required = list(RULES)[:6] if kind == "contract" else list(RULES)
    problems = []
    for field in required:
        options = {value for value, quote in values[field]}
        if not options:
            problems.append("нет поля " + field)
        elif strict and len(options) > 1:
            problems.append("конфликт " + field)
    if strict:
        problems.extend("разобрать: " + s for s in unknown)
    if problems or not strict:
        return values, problems
    data = {k: values[k][0][0] for k in required}
    if data["customer"] == data["provider"]:
        problems.append("совпали стороны")
    if data["price"][0] <= 0 or int(data["service"][1]) <= 0:
        problems.append("проверить число")
    days, unit = data["payment"]
    if not unit or int(days) <= 0:
        problems.append("уточнить срок оплаты")
    try:
        first, last = map(date, data["plan"])
        if first >= last:
            problems.append("порядок дат")
        if kind == "act":
            fact_topic, f1, f2, fact_min = data["fact"]
            actual = (date(f1), date(f2))
            if (fact_topic, fact_min) != data["service"]:
                problems.append("сверить объем услуг")
            if actual != (first, last):
                problems.append("сверить перенос")
            if date(data["act_date"][0]) < max(actual):
                problems.append("дата акта")
    except ValueError:
        problems.append("несуществующая дата")
    return values, problems

def draft(text, kind):
    values, problems = validate(text, kind)
    if problems:
        return [], problems
    data = {k: items[0][0] for k,items in values.items() if items}
    customer, provider = data['customer'][0], data['provider'][0]
    topic, minutes = data['service']
    price = f"{data['price'][0]:,}".replace(',', ' ')
    d1, d2 = data['plan']
    days, unit = data['payment']
    if kind == 'contract':
        return ["Договор возмездного оказания консультационных услуг",
                f"Заказчик — {customer}. Исполнитель — {provider}.",
                f"1. Предмет договора. Исполнитель обязуется провести для Заказчика две консультации по {topic} продолжительностью {minutes} минут каждая. Заказчик обязуется оплатить услуги.",
                f"2. Даты консультаций. Первая встреча состоится {d1}, вторая — {d2}.",
                f"3. Цена и оплата. Общая стоимость двух консультаций составляет {price} рублей. Заказчик оплачивает услуги в течение {days} {unit} дней после подписания акта обеими сторонами."], []
    topic, f1, f2, minutes = data['fact']
    return ["Акт об оказании консультационных услуг", f"Дата составления — {data['act_date'][0]}.",
            f"Заказчик — {customer}. Исполнитель — {provider}.",
            f"Исполнитель провёл две консультации по {topic} продолжительностью {minutes} минут каждая. Даты проведения — {f1} и {f2}.",
            f"Стоимость оказанных услуг — {price} рублей. Заказчик принял обе консультации без замечаний."], []

def testcases():
    b, r = BASE, REPORT
    return [
        ('01','contract',b,True),('02','contract',b[::-1],True),
        ('03','contract',b[:4]+b[5:],False),
        ('04','contract',b+['Общая цена — 54 000 рублей.'],False),
        ('05','contract',b[:-1]+[b[-1].replace('рабочих ','')],False),
        ('06','contract',[s.replace('19.11.2026','31.11.2026') for s in b],False),
        ('07','act',b+r,True),('08','act',b,False),
        ('09','act',b+[r[0].replace('19.11','18.11')]+r[1:],False),
        ('10','act',b+[r[0],'По второй встрече есть замечания.',r[2]],False),
        ('11','contract',[s.replace('Общая цена — 48 000 рублей','Обе встречи вместе стоят 48 000 рублей') for s in b],True),
        ('12','contract',b+['За просрочку предусмотреть пеню 0,1 % в день.'],False),
        ('13','act',b+[r[0].replace('90 минут','60 минут')]+r[1:],False),
        ('14','act',b+r[:2]+[r[2].replace('20.11','15.11')],False)]
if __name__ == "__main__":
    for id,kind,parts,expected in testcases():
        source=' '.join(parts)
        _, p0=validate(source,kind,False)
        lines, issues=draft(source,kind)
        print(id,expected,not p0,not issues,','.join(issues))
        if lines:
            d=Document()
            for line in lines:
                d.add_paragraph(line)
            path=Path(__file__).parent / ('test-'+id+'.docx')
            d.save(path)
            assert [p.text for p in Document(path).paragraphs]==lines
    for kind,parts in [('contract',BASE),('act',BASE+REPORT)]:
        print('\n'.join(draft(' '.join(parts),kind)[0]))
