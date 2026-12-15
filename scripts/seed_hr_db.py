"""Build the synthetic HR database for Ghaf Digital Systems.

    python scripts/seed_hr_db.py              # drop + recreate the hr schema and load it
    python scripts/seed_hr_db.py --dry-run    # generate only, print a summary

Output is deterministic for a given --seed and --as-of, so eval answers
("how many annual leave days does GDS-10023 have left?") stay stable.

Reads DATABASE_URL and the agent role passwords from .env.
"""

import argparse
import json
import os
import random
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from faker import Faker

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / "hr_agent" / "db" / "schema.sql"
ROLES_SQL = ROOT / "hr_agent" / "db" / "roles.sql"
NAME_POOL = ROOT / "data" / "seed" / "name_pool.json"
SAMPLE_RECORDS = ROOT / "data" / "raw" / "samples" / "records.json"

UAE_TZ = timezone(timedelta(hours=4))
MISSING_ID = "GDS-19871"   # used by SL-007 as the "unknown employee" case
YEARS = (2025, 2026)

DEPARTMENTS = {
    "EXEC": ("Executive Office", "المكتب التنفيذي", "Dubai"),
    "HR":   ("Human Resources", "الموارد البشرية", "Dubai"),
    "FIN":  ("Finance", "المالية", "Dubai"),
    "ENG":  ("Engineering", "الهندسة", "Dubai"),
    "DATA": ("Data & AI", "البيانات والذكاء الاصطناعي", "Abu Dhabi"),
    "DLV":  ("Client Delivery", "تنفيذ المشاريع", "Abu Dhabi"),
    "SAL":  ("Sales & Partnerships", "المبيعات والشراكات", "Dubai"),
    "OPS":  ("IT & Operations", "تقنية المعلومات والعمليات", "Dubai"),
}

TITLES = {
    "ceo":        ("Chief Executive Officer", "الرئيس التنفيذي"),
    "ea":         ("Executive Assistant", "مساعد تنفيذي"),
    "hr_dir":     ("HR Director", "مدير الموارد البشرية"),
    "hr_ops":     ("HR Operations Manager", "مدير عمليات الموارد البشرية"),
    "hr_spec":    ("HR Specialist", "أخصائي موارد بشرية"),
    "payroll":    ("Payroll Officer", "مسؤول الرواتب"),
    "hr_coord":   ("HR Coordinator", "منسق موارد بشرية"),
    "fin_dir":    ("Finance Director", "المدير المالي"),
    "acc_mgr":    ("Accounts Manager", "مدير الحسابات"),
    "sr_acc":     ("Senior Accountant", "محاسب أول"),
    "acc":        ("Accountant", "محاسب"),
    "acc_asst":   ("Accounts Assistant", "مساعد حسابات"),
    "eng_dir":    ("Director of Engineering", "مدير الهندسة"),
    "em_plat":    ("Engineering Manager, Platform", "مدير الهندسة - المنصة"),
    "em_apps":    ("Engineering Manager, Applications", "مدير الهندسة - التطبيقات"),
    "lead_swe":   ("Lead Software Engineer", "مهندس برمجيات رئيسي"),
    "sr_swe":     ("Senior Software Engineer", "مهندس برمجيات أول"),
    "swe":        ("Software Engineer", "مهندس برمجيات"),
    "jr_swe":     ("Junior Software Engineer", "مهندس برمجيات مبتدئ"),
    "devops":     ("DevOps Engineer", "مهندس DevOps"),
    "qa":         ("QA Engineer", "مهندس ضمان الجودة"),
    "data_head":  ("Head of Data & AI", "رئيس البيانات والذكاء الاصطناعي"),
    "ds_mgr":     ("Data Science Manager", "مدير علوم البيانات"),
    "sr_ds":      ("Senior Data Scientist", "عالم بيانات أول"),
    "mle":        ("Machine Learning Engineer", "مهندس تعلم آلي"),
    "sr_de":      ("Senior Data Engineer", "مهندس بيانات أول"),
    "de":         ("Data Engineer", "مهندس بيانات"),
    "da":         ("Data Analyst", "محلل بيانات"),
    "jr_da":      ("Junior Data Analyst", "محلل بيانات مبتدئ"),
    "dlv_dir":    ("Director of Client Delivery", "مدير تنفيذ المشاريع"),
    "pm":         ("Project Manager", "مدير مشروع"),
    "architect":  ("Solution Architect", "مهندس حلول"),
    "sr_cons":    ("Senior Consultant", "مستشار أول"),
    "cons":       ("Consultant", "مستشار"),
    "ba":         ("Business Analyst", "محلل أعمال"),
    "sal_dir":    ("Sales Director", "مدير المبيعات"),
    "partner_mgr": ("Partnerships Manager", "مدير الشراكات"),
    "am":         ("Account Manager", "مدير حسابات العملاء"),
    "sales_exec": ("Sales Executive", "تنفيذي مبيعات"),
    "sales_coord": ("Sales Coordinator", "منسق مبيعات"),
    "ops_head":   ("Head of IT & Operations", "رئيس تقنية المعلومات والعمليات"),
    "it_eng":     ("IT Support Engineer", "مهندس دعم تقني"),
    "it_tech":    ("IT Support Technician", "فني دعم تقني"),
    "office_adm": ("Office Administrator", "مسؤول إداري"),
}

# The 8 people who appear on the sample certificates. Their IDs and names must
# match data/raw/samples/records.json exactly.
FIXED = {
    "GDS-10023": dict(gender="M", nationality="AE", hire=date(2019, 2, 10)),
    "GDS-10047": dict(gender="F", nationality="AE", hire=date(2021, 6, 1)),
    "GDS-10058": dict(gender="M", nationality="GH", hire=date(2023, 1, 15)),
    "GDS-10075": dict(gender="F", nationality="JO", hire=date(2022, 9, 5)),
    "GDS-10091": dict(gender="M", nationality="AE", hire=date(2024, 3, 3)),
    "GDS-10112": dict(gender="F", nationality="IN", hire=date(2022, 4, 18)),
    "GDS-10134": dict(gender="F", nationality="AE", hire=date(2020, 11, 1)),
    "GDS-10156": dict(gender="M", nationality="IR", hire=date(2024, 7, 21)),
}

# key, dept, grade, title, reports_to, extra
ORG = [
    ("ceo", "EXEC", "E2", "ceo", None, {"hire": date(2014, 1, 12)}),
    ("ea", "EXEC", "G3", "ea", "ceo", {}),

    ("hr_dir", "HR", "E1", "hr_dir", "ceo", {"head": True}),
    ("hr_ops", "HR", "M1", "hr_ops", "hr_dir", {}),
    ("fatima", "HR", "G4", "hr_spec", "hr_ops", {"id": "GDS-10047"}),
    ("payroll", "HR", "G3", "payroll", "hr_ops", {}),
    ("hr_coord", "HR", "G2", "hr_coord", "hr_ops", {}),

    ("fin_dir", "FIN", "E1", "fin_dir", "ceo", {"head": True}),
    ("acc_mgr", "FIN", "M1", "acc_mgr", "fin_dir", {}),
    ("ahmed", "FIN", "G3", "acc", "acc_mgr", {"id": "GDS-10091"}),
    ("sr_acc", "FIN", "G4", "sr_acc", "acc_mgr", {}),
    ("acc_asst", "FIN", "G2", "acc_asst", "acc_mgr", {}),

    ("eng_dir", "ENG", "E1", "eng_dir", "ceo", {"head": True}),
    ("em_plat", "ENG", "M2", "em_plat", "eng_dir", {}),
    ("em_apps", "ENG", "M2", "em_apps", "eng_dir", {}),
    ("omar", "ENG", "G5", "sr_swe", "em_plat", {"id": "GDS-10023"}),
    ("plat1", "ENG", "G5", "sr_swe", "em_plat", {}),
    ("plat2", "ENG", "G4", "swe", "em_plat", {}),
    ("plat3", "ENG", "G4", "swe", "em_plat", {}),
    ("plat4", "ENG", "G4", "devops", "em_plat", {}),
    ("apps1", "ENG", "G6", "lead_swe", "em_apps", {}),
    ("apps2", "ENG", "G4", "swe", "em_apps", {}),
    ("apps3", "ENG", "G4", "swe", "em_apps", {}),
    ("apps4", "ENG", "G3", "qa", "em_apps", {}),
    ("apps5", "ENG", "G2", "jr_swe", "em_apps", {"hire": date(2026, 9, 14)}),   # still on probation
    ("eng_left", "ENG", "G4", "swe", "em_apps", {"end": date(2025, 8, 31)}),

    ("data_head", "DATA", "E1", "data_head", "ceo", {"head": True}),
    ("ds_mgr", "DATA", "M2", "ds_mgr", "data_head", {}),
    ("rania", "DATA", "G5", "sr_ds", "ds_mgr", {"id": "GDS-10075"}),
    ("priya", "DATA", "G4", "mle", "ds_mgr", {"id": "GDS-10112"}),
    ("data1", "DATA", "G5", "sr_de", "ds_mgr", {}),
    ("data2", "DATA", "G4", "de", "ds_mgr", {}),
    ("data3", "DATA", "G3", "da", "ds_mgr", {}),
    ("data4", "DATA", "G2", "jr_da", "ds_mgr", {"hire": date(2026, 5, 4)}),

    ("dlv_dir", "DLV", "E1", "dlv_dir", "ceo", {"head": True}),
    ("pm", "DLV", "M1", "pm", "dlv_dir", {}),
    ("daniel", "DLV", "G4", "cons", "pm", {"id": "GDS-10058"}),
    ("dlv1", "DLV", "G6", "architect", "pm", {}),
    ("dlv2", "DLV", "G5", "sr_cons", "pm", {}),
    ("dlv3", "DLV", "G4", "cons", "pm", {}),
    ("dlv4", "DLV", "G3", "ba", "pm", {}),

    ("sal_dir", "SAL", "E1", "sal_dir", "ceo", {"head": True}),
    ("partner_mgr", "SAL", "M1", "partner_mgr", "sal_dir", {}),
    ("mariam", "SAL", "G4", "am", "partner_mgr", {"id": "GDS-10134"}),
    ("sal1", "SAL", "G4", "am", "partner_mgr", {}),
    ("sal2", "SAL", "G3", "sales_exec", "partner_mgr", {}),
    ("sal3", "SAL", "G2", "sales_coord", "partner_mgr", {}),
    ("sal_left", "SAL", "G3", "sales_exec", "partner_mgr", {"end": date(2026, 3, 31)}),

    ("ops_head", "OPS", "M3", "ops_head", "ceo", {"head": True}),
    ("hassan", "OPS", "G3", "it_eng", "ops_head", {"id": "GDS-10156"}),
    ("ops1", "OPS", "G2", "it_tech", "ops_head", {}),
    ("ops2", "OPS", "G3", "office_adm", "ops_head", {}),
]

# Monthly total package in AED, per grade
SALARY_BANDS = {
    "G1": (6_000, 8_000), "G2": (8_000, 11_000), "G3": (11_000, 15_000),
    "G4": (15_000, 20_000), "G5": (20_000, 27_000), "G6": (27_000, 34_000),
    "M1": (32_000, 40_000), "M2": (38_000, 48_000), "M3": (45_000, 55_000),
    "E1": (55_000, 75_000), "E2": (85_000, 100_000),
}
TRANSPORT = {"G": 1_200, "M": 2_000, "E": 3_000}

NATIONALITY_MIX = [("AE", 24), ("ARAB", 20), ("IN", 22), ("PH", 12), ("PK", 10), ("GB", 8)]

FACILITY_PREFIXES = ["AWM", "RSH", "MDC", "NMC", "KHC", "ALZ"]

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
             "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

# category, priority, (subject_en, body_en), (subject_ar, body_ar)
TICKET_TEMPLATES = [
    ("payroll", "high",
     ("Housing allowance missing from {month_en} payslip",
      "My payslip for {month_en} doesn't include the housing allowance. Can you check and correct it?"),
     ("بدل السكن غير موجود في كشف راتب {month_ar}",
      "كشف راتب شهر {month_ar} لا يتضمن بدل السكن. أرجو التحقق وتصحيح المبلغ.")),
    ("payroll", "normal",
     ("Overtime not paid for {month_en}",
      "I worked approved overtime in {month_en} but it isn't on my payslip."),
     ("لم يتم صرف العمل الإضافي لشهر {month_ar}",
      "عملت ساعات إضافية معتمدة في شهر {month_ar} ولم تظهر في كشف الراتب.")),
    ("payroll", "normal",
     ("Update my bank account (IBAN)",
      "I've moved my salary account to a new bank. Please update my IBAN before the next payroll run."),
     ("تحديث رقم الحساب البنكي (IBAN)",
      "قمت بتحويل حساب الراتب إلى بنك جديد، أرجو تحديث رقم الآيبان قبل صرف الراتب القادم.")),
    ("documents", "normal",
     ("Salary certificate for bank",
      "Please issue a salary certificate addressed to my bank. I need it for a personal loan application."),
     ("شهادة راتب للبنك",
      "أرجو إصدار شهادة راتب موجهة إلى البنك لتقديم طلب قرض شخصي.")),
    ("documents", "low",
     ("No-objection letter for driving licence",
      "I need an NOC from the company to open a driving licence file with the RTA."),
     ("رسالة عدم ممانعة لرخصة القيادة",
      "أحتاج رسالة عدم ممانعة من الشركة لفتح ملف رخصة قيادة.")),
    ("documents", "normal",
     ("Experience letter",
      "Could HR issue an experience letter showing my title and joining date?"),
     ("شهادة خبرة",
      "هل يمكن إصدار شهادة خبرة توضح المسمى الوظيفي وتاريخ الالتحاق؟")),
    ("benefits", "high",
     ("Add newborn to medical insurance",
      "My child was born last week. What documents do you need to add them to my medical insurance?"),
     ("إضافة المولود إلى التأمين الصحي",
      "رزقت بمولود الأسبوع الماضي، ما المستندات المطلوبة لإضافته إلى التأمين الصحي؟")),
    ("benefits", "normal",
     ("Medical insurance card not received",
      "I haven't received my insurance card after the renewal. The clinic is asking for it."),
     ("لم أستلم بطاقة التأمين الصحي",
      "لم أستلم بطاقة التأمين بعد التجديد والعيادة تطلبها.")),
    ("visa", "normal",
     ("Emirates ID renewal",
      "My Emirates ID expires next month. Please start the renewal."),
     ("تجديد الهوية الإماراتية",
      "تنتهي هويتي الإماراتية الشهر القادم، أرجو البدء في إجراءات التجديد.")),
    ("visa", "normal",
     ("Documents for spouse residence visa",
      "I'm sponsoring my wife's visa and need a copy of my labour contract and a salary certificate."),
     ("مستندات إقامة الزوجة",
      "أقوم بكفالة زوجتي وأحتاج نسخة من عقد العمل وشهادة راتب.")),
    ("leave", "normal",
     ("Annual leave balance looks wrong",
      "GhafHR shows fewer annual leave days than I expected. Could you check how my balance was calculated?"),
     ("رصيد الإجازة السنوية غير صحيح",
      "يظهر في النظام رصيد إجازة سنوية أقل مما أتوقع، أرجو مراجعة طريقة الاحتساب.")),
    ("leave", "low",
     ("Carrying forward leave",
      "I have around 15 days left this year. How many can I carry into next year?"),
     ("ترحيل الإجازة",
      "تبقى لدي حوالي 15 يوماً هذا العام، كم يوماً يمكنني ترحيله للعام القادم؟")),
    ("other", "low",
     ("Change of address",
      "I've moved to a new apartment and want to update my address on file."),
     ("تغيير العنوان",
      "انتقلت إلى شقة جديدة وأرغب في تحديث عنواني في الملف.")),
]

ANNUAL_REASONS = ["Family vacation", "Travelling home", "Personal matters",
                  "Family wedding", "Rest", "Travel", None]


@dataclass
class Employee:
    key: str
    employee_id: str
    name_en: str
    name_ar: str
    email: str
    phone: str
    gender: str
    nationality: str
    date_of_birth: date
    dept_code: str
    job_title_en: str
    job_title_ar: str
    grade: str
    manager_key: str | None
    work_location: str
    hire_date: date
    probation_end: date
    end_date: date | None = None
    manager_id: str | None = None
    blocked: list = field(default_factory=list)   # (start, end) windows with no generated leave

    @property
    def status(self):
        return "resigned" if self.end_date else "active"


def add_months(d, months):
    y, m = divmod(d.month - 1 + months, 12)
    y += d.year
    m += 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue


def workdays(start, end):
    n = 0
    d = start
    while d <= end:
        if d.weekday() < 5:   # Sat/Sun are rest days (handbook 3.1.3)
            n += 1
        d += timedelta(days=1)
    return n


def add_workdays(start, count):
    """End date of a leave that starts on `start` and covers `count` working days."""
    d = start
    left = count - 1
    while left > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            left -= 1
    return d


def annual_entitlement(emp, year):
    """Full-year ANNUAL entitlement under handbook 4.2.

    Accrues monthly from the joining date: 2 days/month in the first year,
    2.5 after that (30/yr), 2.75 once the employee has 5 years (33/yr).
    """
    total = 0.0
    for month in range(1, 13):
        month_end = add_months(date(year, month, 1), 1) - timedelta(days=1)
        if month_end < emp.hire_date:
            continue
        if emp.end_date and date(year, month, 1) > emp.end_date:
            break
        tenure = (month_end.year - emp.hire_date.year) * 12 + month_end.month - emp.hire_date.month
        if tenure < 12:
            total += 2
        elif tenure < 60:
            total += 2.5
        else:
            total += 2.75
    return round(total * 2) / 2


class Generator:
    def __init__(self, seed, as_of):
        self.rng = random.Random(seed)
        self.fake = Faker("en_US")
        self.fake.seed_instance(seed)
        self.as_of = as_of
        self.pool = json.loads(NAME_POOL.read_text(encoding="utf-8"))
        self.samples = json.loads(SAMPLE_RECORDS.read_text(encoding="utf-8"))
        self.used_names = set()
        self.used_emails = set()
        self.employees: list[Employee] = []
        self.salaries = []
        self.leave_requests = []
        self.balances = []
        self.tickets = []

    # ---------- people ----------

    def _pick_name(self, nationality, gender):
        group = self.pool["ARAB"] if nationality in self.pool["ARAB"]["countries"] else self.pool[nationality]
        firsts = group["male"] if gender == "M" else group["female"]
        for _ in range(100):
            first = self.rng.choice(firsts)
            family = self.rng.choice(group["family"])
            if group["patronymic"]:
                father = self.rng.choice(group["male"])
                if father == first:
                    continue
                en = f"{first[0]} {father[0]} {family[0]}"
                ar = f"{first[1]} {father[1]} {family[1]}"
            else:
                en = f"{first[0]} {family[0]}"
                ar = f"{first[1]} {family[1]}"
            if en not in self.used_names:
                self.used_names.add(en)
                return en, ar
        raise RuntimeError("ran out of unique names, add more to name_pool.json")

    def _email(self, name_en):
        parts = name_en.lower().split()
        first, last = parts[0], parts[-1]
        if len(parts) >= 2 and parts[-2] == "al":
            last = "al" + last
        base = re.sub(r"[^a-z.]", "", f"{first}.{last}")
        email, n = f"{base}@ghafsystems.ae", 2
        while email in self.used_emails:
            email = f"{base}{n}@ghafsystems.ae"
            n += 1
        self.used_emails.add(email)
        return email

    def _phone(self):
        return f"+971 5{self.rng.choice('024568')} {self.rng.randint(100, 999)} {self.rng.randint(1000, 9999)}"

    def _hire_date(self, grade):
        if grade.startswith("E"):
            lo, hi = date(2015, 1, 1), date(2021, 12, 31)
        elif grade.startswith("M"):
            lo, hi = date(2016, 1, 1), date(2023, 6, 30)
        else:
            lo, hi = date(2017, 1, 1), date(2025, 6, 30)
        return self.fake.date_between(lo, hi)

    def _dob(self, grade):
        lo_age, hi_age = {"G": (23, 45), "M": (32, 52), "E": (40, 58)}[grade[0]]
        return self.fake.date_between(
            self.as_of - timedelta(days=365 * hi_age), self.as_of - timedelta(days=365 * lo_age)
        )

    def _nationality(self):
        codes, weights = zip(*NATIONALITY_MIX)
        pick = self.rng.choices(codes, weights)[0]
        if pick == "ARAB":
            pick = self.rng.choice(self.pool["ARAB"]["countries"])
        return pick

    def build_employees(self):
        fixed_names = {e["employee_id"]: e for e in self.samples["employees"]}
        for e in fixed_names.values():
            self.used_names.add(e["name_en"])

        taken_ids = set(FIXED) | {MISSING_ID}
        by_key = {}
        for key, dept, grade, title, boss, extra in ORG:
            if "id" in extra:
                emp_id = extra["id"]
                info = FIXED[emp_id]
                gender, nationality, hire = info["gender"], info["nationality"], info["hire"]
                name_en, name_ar = fixed_names[emp_id]["name_en"], fixed_names[emp_id]["name_ar"]
            else:
                emp_id = "GDS-10001" if key == "ceo" else None
                while emp_id is None or emp_id in taken_ids:
                    emp_id = f"GDS-{self.rng.randint(10002, 10400)}"
                gender = "M" if self.rng.random() < 0.6 else "F"
                nationality = self._nationality()
                hire = extra.get("hire") or self._hire_date(grade)
                name_en, name_ar = self._pick_name(nationality, gender)
            taken_ids.add(emp_id)

            if "end" in extra:
                # people who left should have joined a while before
                hire = min(hire, extra["end"] - timedelta(days=700))

            emp = Employee(
                key=key, employee_id=emp_id, name_en=name_en, name_ar=name_ar,
                email=self._email(name_en), phone=self._phone(), gender=gender,
                nationality=nationality, date_of_birth=self._dob(grade), dept_code=dept,
                job_title_en=TITLES[title][0], job_title_ar=TITLES[title][1], grade=grade,
                manager_key=boss, work_location=DEPARTMENTS[dept][2], hire_date=hire,
                probation_end=add_months(hire, 6), end_date=extra.get("end"),
            )
            self.employees.append(emp)
            by_key[key] = emp

        for emp in self.employees:
            if emp.manager_key:
                emp.manager_id = by_key[emp.manager_key].employee_id

        self.by_key = by_key
        self.by_id = {e.employee_id: e for e in self.employees}
        self.dept_heads = {dept: by_key[key].employee_id
                           for key, dept, *_, extra in ORG if extra.get("head")}
        self.dept_heads["EXEC"] = by_key["ceo"].employee_id

        # keep generated leave away from the dates on the sample certificates,
        # so the document agent can still file those requests itself
        for doc in self.samples["documents"]:
            f = doc["fields"]
            emp = self.by_id.get(f.get("employee_id"))
            if emp and f.get("end_date"):
                start = date.fromisoformat(f.get("start_date") or f["end_date"])
                end = date.fromisoformat(f["end_date"])
                emp.blocked.append((min(start, end) - timedelta(days=3), max(start, end) + timedelta(days=3)))

    # ---------- salaries ----------

    def build_salaries(self):
        for emp in self.employees:
            lo, hi = SALARY_BANDS[emp.grade]
            target = self.rng.randint(lo, hi)
            last_day = emp.end_date or self.as_of

            # April increments for every year after joining
            changes = []
            y = emp.hire_date.year + 1
            while date(y, 4, 1) <= last_day:
                promoted = self.rng.random() < 0.12
                pct = self.rng.uniform(0.10, 0.15) if promoted else self.rng.uniform(0.02, 0.05)
                changes.append((date(y, 4, 1), pct, "promotion" if promoted else "annual_increment"))
                y += 1

            factor = 1.0
            for _, pct, _ in changes:
                factor *= 1 + pct
            total = target / factor

            self.salaries.append(self._salary_row(emp, emp.hire_date, total, "joining"))
            for eff, pct, reason in changes:
                total *= 1 + pct
                self.salaries.append(self._salary_row(emp, eff, total, reason))

    def _salary_row(self, emp, effective_from, total, reason):
        transport = TRANSPORT[emp.grade[0]]
        basic = round(total * 0.58, -2)
        housing = round(total * 0.25, -2)
        other = max(0, round(total - basic - housing - transport, -2))
        return dict(employee_id=emp.employee_id, effective_from=effective_from, basic=basic,
                    housing=housing, transport=transport, other_allowance=other, change_reason=reason)

    # ---------- leave ----------

    def _free(self, emp, start, end, taken):
        for s, e in taken + emp.blocked:
            if start <= e and end >= s:
                return False
        return True

    def _random_start(self, lo, hi):
        if hi < lo:
            return None
        d = lo + timedelta(days=self.rng.randint(0, (hi - lo).days))
        while d.weekday() >= 5:
            d += timedelta(days=1)
        return d if d <= hi else None

    def _stamp(self, d, lo_hour=8, hi_hour=18):
        t = time(self.rng.randint(lo_hour, hi_hour - 1), self.rng.randint(0, 59))
        return datetime.combine(d, t, tzinfo=UAE_TZ)

    def _add_request(self, emp, leave_type, start, end, days, reason=None, doc=None, force_status=None):
        if force_status:
            status = force_status
        elif start > self.as_of:
            status = "pending" if self.rng.random() < 0.6 else "approved"
        else:
            r = self.rng.random()
            status = "approved" if r < 0.9 else ("rejected" if r < 0.95 else "cancelled")

        lead = self.rng.randint(5, 30) if days <= 5 else self.rng.randint(20, 45)
        if leave_type in ("SICK", "BEREAVEMENT"):
            lead = -self.rng.randint(0, 2)      # raised on/after the first day
        submitted_day = start - timedelta(days=lead)
        if status == "pending":
            submitted_day = self.as_of - timedelta(days=self.rng.randint(0, 9))
        submitted_day = min(submitted_day, self.as_of)
        submitted_at = self._stamp(submitted_day)

        decided_at = None
        if status in ("approved", "rejected"):
            decided_day = min(submitted_day + timedelta(days=self.rng.randint(0, 3)), self.as_of)
            decided_at = max(self._stamp(decided_day), submitted_at + timedelta(minutes=30))

        self.leave_requests.append(dict(
            employee_id=emp.employee_id, leave_type=leave_type, start_date=start, end_date=end,
            days=days, status=status, reason=reason, approver_id=emp.manager_id,
            submitted_at=submitted_at, decided_at=decided_at, document_ref=doc,
        ))
        return status

    def _cert_no(self, year):
        return f"{self.rng.choice(FACILITY_PREFIXES)}-{year}-{self.rng.randint(10000, 99999):05d}"

    def build_leave(self):
        carry = {}
        for emp in self.employees:
            taken = []
            for year in YEARS:
                first = max(date(year, 1, 1), emp.hire_date)
                last = min(date(year, 12, 31), emp.end_date or date(year, 12, 31))
                if first > last:
                    continue

                # carry forward from last year (handbook 4.2.8 caps it at 10)
                if year == YEARS[0]:
                    cf = float(self.rng.randint(0, 10)) if emp.hire_date < date(year - 1, 1, 1) else 0.0
                else:
                    cf = carry.get(emp.employee_id, 0.0)
                entitled = annual_entitlement(emp, year)
                budget = entitled + cf
                target = budget * self.rng.uniform(0.4, 0.95)
                if year == self.as_of.year and emp.end_date is None:
                    target = budget * self.rng.uniform(0.3, 0.85)

                used = pending = 0.0
                # no annual leave in the first six months (4.2.4)
                lo = max(first, emp.probation_end)
                for _ in range(12):
                    if used + pending >= target:
                        break
                    length = self.rng.choice([1, 2, 3, 3, 4, 5, 5, 8, 10])
                    if used + pending + length > budget:
                        continue
                    start = self._random_start(lo, last)
                    if not start:
                        break
                    end = add_workdays(start, length)
                    if end > last or not self._free(emp, start, end, taken):
                        continue
                    status = self._add_request(emp, "ANNUAL", start, end, length,
                                               reason=self.rng.choice(ANNUAL_REASONS))
                    if status in ("approved", "pending"):
                        taken.append((start, end))
                        if status == "approved":
                            used += length
                        else:
                            pending += length

                carry[emp.employee_id] = float(min(10, budget - used - pending))
                self.balances.append(dict(employee_id=emp.employee_id, year=year, leave_type="ANNUAL",
                                          entitled=entitled, carried_forward=cf, used=used, pending=pending))

                # sick leave, only after probation (4.3.2)
                sick_used = 0.0
                sick_lo = max(first, emp.probation_end)
                for _ in range(self.rng.choice([0, 0, 1, 1, 2, 3])):
                    start = self._random_start(sick_lo, min(last, self.as_of - timedelta(days=3)))
                    if not start:
                        break
                    length = self.rng.choice([1, 1, 2, 2, 3, 4])
                    end = start + timedelta(days=length - 1)
                    if not self._free(emp, start, end, taken):
                        continue
                    doc = None if length == 1 and self.rng.random() < 0.6 else self._cert_no(year)
                    self._add_request(emp, "SICK", start, end, length,
                                      reason="Self-certified" if doc is None else "Medical certificate attached",
                                      doc=doc, force_status="approved")
                    taken.append((start, end))
                    sick_used += length
                if emp.probation_end <= last:
                    self.balances.append(dict(employee_id=emp.employee_id, year=year, leave_type="SICK",
                                              entitled=90, carried_forward=0, used=sick_used, pending=0))
                else:
                    self.balances.append(dict(employee_id=emp.employee_id, year=year, leave_type="SICK",
                                              entitled=0, carried_forward=0, used=0, pending=0))

        self._one_off_leave()

    def _one_off_leave(self):
        """A handful of parental / bereavement / study / Hajj requests."""
        active = [e for e in self.employees if not e.end_date and e.probation_end < date(2025, 6, 1)]
        candidates = self.rng.sample(active, 8)

        plans = [
            ("PARENTAL", 10, "Birth of child", True),
            ("PARENTAL", 5, "Birth of child (first half)", True),
            ("BEREAVEMENT", 3, "Death of a parent", False),
            ("BEREAVEMENT", 3, "Death of a grandparent", False),
            ("STUDY", 4, "Final exams - MSc", True),
            ("UNPAID", 5, "Extended family visit", False),
        ]
        for emp, (lt, days, reason, workday_count) in zip(candidates, plans):
            for _ in range(20):
                start = self._random_start(date(2025, 2, 1), date(2026, 11, 30))
                end = add_workdays(start, days) if workday_count else start + timedelta(days=days - 1)
                taken = [(r["start_date"], r["end_date"]) for r in self.leave_requests
                         if r["employee_id"] == emp.employee_id and r["status"] in ("approved", "pending")]
                if self._free(emp, start, end, taken):
                    doc = f"DOC-{start.year}-{self.rng.randint(1000, 9999)}" if lt != "UNPAID" else None
                    self._add_request(emp, lt, start, end, days, reason=reason, doc=doc, force_status="approved")
                    break

        muslim = [e for e in candidates[6:] + active if e.nationality in ("AE", "EG", "JO", "SY", "PK")]
        if muslim:
            emp = muslim[0]
            start, end = date(2025, 5, 31), date(2025, 6, 9)
            taken = [(r["start_date"], r["end_date"]) for r in self.leave_requests
                     if r["employee_id"] == emp.employee_id and r["status"] in ("approved", "pending")]
            if self._free(emp, start, end, taken):
                self._add_request(emp, "HAJJ", start, end, 10, reason="Hajj 1446",
                                  doc=f"HAJ-2025-{self.rng.randint(1000, 9999)}", force_status="approved")

    def number_requests(self):
        self.leave_requests.sort(key=lambda r: r["submitted_at"])
        counters = defaultdict(int)
        for r in self.leave_requests:
            y = r["submitted_at"].year
            counters[y] += 1
            r["request_id"] = f"LR-{y}-{counters[y]:05d}"

    # ---------- tickets ----------

    def build_tickets(self, count=60):
        hr = self.by_key
        handlers = {
            "payroll": [hr["payroll"].employee_id],
            "visa": [hr["hr_coord"].employee_id],
            "documents": [hr["fatima"].employee_id, hr["hr_coord"].employee_id],
        }
        default_handlers = [hr["fatima"].employee_id, hr["hr_ops"].employee_id]

        active = [e for e in self.employees if e.end_date is None]
        # every sample employee gets at least one ticket, the rest are random
        owners = [self.by_id[i] for i in FIXED] + [self.rng.choice(active) for _ in range(count - len(FIXED))]

        start = date(2025, 6, 1)
        span = (self.as_of - start).days
        for emp in owners:
            cat, prio, en, ar = self.rng.choice(TICKET_TEMPLATES)
            created_day = max(start + timedelta(days=self.rng.randint(0, span)), emp.hire_date)
            created_at = self._stamp(created_day)
            prev = add_months(date(created_day.year, created_day.month, 1), -1)
            fmt = dict(month_en=MONTHS_EN[prev.month - 1], month_ar=MONTHS_AR[prev.month - 1])

            arabic = emp.nationality in ("AE", "EG", "JO", "LB", "SY") and self.rng.random() < 0.55
            subject, body = (ar if arabic else en)
            age = (self.as_of - created_day).days
            if age > 30:
                status = self.rng.choice(["resolved", "closed", "closed"])
            elif age > 7:
                status = self.rng.choice(["resolved", "in_progress", "closed"])
            else:
                status = self.rng.choice(["open", "open", "in_progress"])

            if status == "open":
                updated_at = created_at
            else:
                upd_day = min(created_day + timedelta(days=self.rng.randint(0, min(age, 10))), self.as_of)
                updated_at = max(self._stamp(upd_day), created_at + timedelta(minutes=15))

            assignee = None if status == "open" and self.rng.random() < 0.5 else \
                self.rng.choice(handlers.get(cat, default_handlers))
            self.tickets.append(dict(
                employee_id=emp.employee_id, category=cat, subject=subject.format(**fmt),
                description=body.format(**fmt), priority=prio, status=status, assigned_to=assignee,
                created_at=created_at, updated_at=updated_at,
                source=self.rng.choice(["portal", "portal", "portal", "email"]),
            ))

        self.tickets.sort(key=lambda t: t["created_at"])
        counters = defaultdict(int)
        for t in self.tickets:
            y = t["created_at"].year
            counters[y] += 1
            t["ticket_id"] = f"HRT-{y}-{counters[y]:04d}"

    def run(self):
        self.build_employees()
        self.build_salaries()
        self.build_leave()
        self.number_requests()
        self.build_tickets()
        self.check()
        return self

    def check(self):
        ids = {e.employee_id for e in self.employees}
        assert MISSING_ID not in ids, f"{MISSING_ID} must not exist"
        assert set(FIXED) <= ids
        assert len(ids) == len(self.employees)
        for b in self.balances:
            avail = b["entitled"] + b["carried_forward"] - b["used"] - b["pending"]
            assert avail >= 0, f"negative balance: {b}"
        # balances should agree with the requests table
        sums = defaultdict(float)
        for r in self.leave_requests:
            if r["leave_type"] in ("ANNUAL", "SICK") and r["status"] in ("approved", "pending"):
                col = "used" if r["status"] == "approved" else "pending"
                sums[(r["employee_id"], r["start_date"].year, r["leave_type"], col)] += float(r["days"])
        for b in self.balances:
            for col in ("used", "pending"):
                got = sums.get((b["employee_id"], b["year"], b["leave_type"], col), 0.0)
                assert abs(got - b[col]) < 0.01, f"{b['employee_id']} {b['year']} {b['leave_type']} {col}"


# ---------- loading ----------

def load(gen, dsn, passwords):
    import psycopg
    from psycopg import sql

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))

            cur.executemany(
                "INSERT INTO hr.departments (dept_code, name_en, name_ar, location) VALUES (%s, %s, %s, %s)",
                [(code, *vals) for code, vals in DEPARTMENTS.items()],
            )

            # insert managers before their reports so the self-FK is happy
            cols = ["employee_id", "name_en", "name_ar", "email", "phone", "gender", "nationality",
                    "date_of_birth", "dept_code", "job_title_en", "job_title_ar", "grade", "manager_id",
                    "work_location", "hire_date", "probation_end", "status", "end_date"]
            cur.executemany(
                f"INSERT INTO hr.employees ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                [tuple(getattr(e, c) for c in cols) for e in gen.employees],
            )
            cur.executemany("UPDATE hr.departments SET head_id = %s WHERE dept_code = %s",
                            [(emp_id, dept) for dept, emp_id in gen.dept_heads.items()])

            _insert_dicts(cur, "hr.salaries", gen.salaries)
            _insert_dicts(cur, "hr.leave_balances", gen.balances)
            _insert_dicts(cur, "hr.leave_requests", gen.leave_requests)
            _insert_dicts(cur, "hr.tickets", gen.tickets)

            cur.execute(ROLES_SQL.read_text(encoding="utf-8"))
            for role, pw in passwords.items():
                if pw:
                    cur.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(pw)))
                else:
                    print(f"warning: no password in .env for {role}, it won't be able to log in")


def _insert_dicts(cur, table, rows):
    if not rows:
        return
    cols = list(rows[0])
    cur.executemany(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
        [tuple(r[c] for c in cols) for r in rows],
    )


def summary(gen):
    active = sum(1 for e in gen.employees if not e.end_date)
    print(f"employees      {len(gen.employees)} ({active} active)")
    print(f"salaries       {len(gen.salaries)}")
    print(f"leave_requests {len(gen.leave_requests)}")
    print(f"leave_balances {len(gen.balances)}")
    print(f"tickets        {len(gen.tickets)}")
    o = gen.by_id["GDS-10023"]
    b = next(x for x in gen.balances if x["employee_id"] == o.employee_id and x["year"] == gen.as_of.year
             and x["leave_type"] == "ANNUAL")
    left = b["entitled"] + b["carried_forward"] - b["used"] - b["pending"]
    print(f"spot check     {o.employee_id} {o.name_en}: {left} annual days available in {gen.as_of.year}")


def main():
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 12, 15),
                    help="the 'today' the data is generated around (default 2026-12-15)")
    ap.add_argument("--dsn", default=os.getenv("DATABASE_URL"))
    ap.add_argument("--dry-run", action="store_true", help="generate and print a summary, don't touch the DB")
    args = ap.parse_args()

    gen = Generator(args.seed, args.as_of).run()
    summary(gen)
    if args.dry_run:
        return
    if not args.dsn:
        ap.error("DATABASE_URL is not set (put it in .env or pass --dsn)")

    load(gen, args.dsn, {
        "ghaf_agent_ro": os.getenv("AGENT_RO_PASSWORD"),
        "ghaf_hr_ro": os.getenv("HR_RO_PASSWORD"),
        "ghaf_actions": os.getenv("ACTIONS_PASSWORD"),
    })
    print("loaded into", args.dsn.rsplit("@", 1)[-1])


if __name__ == "__main__":
    main()
