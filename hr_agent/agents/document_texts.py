"""What the document agent says, in both languages.

These are fixed sentences and not written by the model, so a refusal always gives the
same reason and never invents a rule. The names in braces are fields of Certificate.
"""

UNREADABLE = {
    "en": {
        "not_a_pdf": "I couldn't open this file. Please upload the certificate as a PDF.",
        "locked": "This PDF is protected with a password. Please upload a copy without one.",
        "too_big": "This file is larger than 5 MB. Please upload a smaller copy.",
        "too_long": "This PDF has more than 3 pages. Please upload only the certificate.",
    },
    "ar": {
        "not_a_pdf": "تعذّر فتح هذا الملف. يرجى رفع الشهادة بصيغة PDF.",
        "locked": "هذا الملف محمي بكلمة مرور. يرجى رفع نسخة غير محمية.",
        "too_big": "حجم الملف أكبر من 5 ميغابايت. يرجى رفع نسخة أصغر.",
        "too_long": "يحتوي الملف على أكثر من 3 صفحات. يرجى رفع الشهادة فقط.",
    },
}

PROBLEMS = {
    "en": {
        "not_a_certificate": "This doesn't look like a sick leave or maternity leave certificate.",
        "missing_facility_name": "The name of the clinic or hospital is missing.",
        "missing_facility_license": "The licence number of the clinic or hospital is missing.",
        "missing_doctor_name": "The doctor's name is missing.",
        "missing_patient_name": "The patient's name is missing.",
        "missing_issue_date": "The issue date is missing.",
        "missing_start_date": "The first day of leave is missing.",
        "missing_end_date": "The last day of leave and the number of days are both missing.",
        "missing_expected_delivery_date": "The expected delivery date is missing.",
        "missing_signature": "There is no signature or stamp.",
        "unknown_authority": "The licence number {facility_license} isn't from DHA, DOH or MOHAP. If the certificate "
                             "was issued outside the UAE, it has to be attested, and HR has to check it.",
        "end_before_start": "The leave ends on {end_date}, before it starts on {start_date}.",
        "days_mismatch": "The certificate says {days} day(s), but that isn't the number of days "
                         "from {start_date} to {end_date}.",
        "too_early_for_maternity": "The leave starts on {start_date}, more than 30 days before the expected "
                                   "delivery date, {expected_delivery_date}.",
        "invalid_employee_id_format": "The employee ID reads {employee_id}. It should be GDS- and five digits.",
        "unknown_employee_id": "The employee ID {employee_id} doesn't belong to anyone in the company.",
        "other_employee": "The certificate has another employee's ID, {employee_id}. You can only upload your own.",
        "name_mismatch": "The name on the certificate, {patient_name}, doesn't match your name in the HR records.",
    },
    "ar": {
        "not_a_certificate": "لا يبدو أن هذا الملف شهادة إجازة مرضية أو شهادة إجازة وضع.",
        "missing_facility_name": "اسم العيادة أو المستشفى غير مذكور.",
        "missing_facility_license": "رقم ترخيص العيادة أو المستشفى غير مذكور.",
        "missing_doctor_name": "اسم الطبيب غير مذكور.",
        "missing_patient_name": "اسم المريض غير مذكور.",
        "missing_issue_date": "تاريخ الإصدار غير مذكور.",
        "missing_start_date": "تاريخ بداية الإجازة غير مذكور.",
        "missing_end_date": "تاريخ نهاية الإجازة وعدد أيامها غير مذكورين.",
        "missing_expected_delivery_date": "التاريخ المتوقع للولادة غير مذكور.",
        "missing_signature": "لا يوجد توقيع أو ختم.",
        "unknown_authority": "رقم الترخيص {facility_license} ليس من هيئة الصحة بدبي (DHA) أو دائرة الصحة في أبوظبي (DOH) "
                             "أو وزارة الصحة ووقاية المجتمع (MOHAP). إذا صدرت الشهادة خارج الدولة فيجب أن تكون "
                             "مصدّقة، وعلى الموارد البشرية التحقق منها.",
        "end_before_start": "تنتهي الإجازة في {end_date}، أي قبل بدايتها في {start_date}.",
        "days_mismatch": "عدد الأيام في الشهادة {days}، وهو لا يطابق المدة من {start_date} إلى {end_date}.",
        "too_early_for_maternity": "تبدأ الإجازة في {start_date}، أي قبل أكثر من 30 يوماً من التاريخ المتوقع "
                                   "للولادة {expected_delivery_date}.",
        "invalid_employee_id_format": "الرقم الوظيفي المكتوب هو {employee_id}، والصحيح أن يتكوّن من GDS- وخمسة أرقام.",
        "unknown_employee_id": "الرقم الوظيفي {employee_id} لا يعود لأي موظف في الشركة.",
        "other_employee": "الشهادة تحمل الرقم الوظيفي لموظف آخر ({employee_id}). يمكنك رفع شهاداتك فقط.",
        "name_mismatch": "الاسم في الشهادة ({patient_name}) لا يطابق اسمك في سجلات الموارد البشرية.",
    },
}

TEXT = {
    "en": {
        "refused": "I can't prepare a leave request from this certificate:",
        "refused_end": "Please check the document. If it's wrong, ask the clinic for a corrected certificate. "
                       "If I misread it, open a ticket with HR.",
        "ready": "I read certificate {certificate_no} from {facility_name} and prepared a leave request. "
                 "Please compare the dates with your certificate before you confirm.",
        "no_number": "without a number",
        "blocked": "The certificate is fine, but I can't prepare the request.",
        "late": "Certificates should be uploaded within 2 working days of returning to work, so HR may ask about the delay.",
    },
    "ar": {
        "refused": "لا يمكنني تجهيز طلب إجازة بناءً على هذه الشهادة:",
        "refused_end": "يرجى مراجعة المستند. إذا كان فيه خطأ فاطلب من العيادة شهادة مصححة، "
                       "وإذا كنت قد أخطأت في قراءته فافتح تذكرة لدى الموارد البشرية.",
        "ready": "قرأت الشهادة {certificate_no} الصادرة عن {facility_name} وجهّزت طلب إجازة. "
                 "يرجى مقارنة التواريخ بالشهادة قبل التأكيد.",
        "no_number": "بدون رقم",
        "blocked": "الشهادة سليمة، لكن لا يمكنني تجهيز الطلب.",
        "late": "يجب رفع الشهادة خلال يومي عمل من العودة إلى العمل، لذلك قد تسألك الموارد البشرية عن سبب التأخير.",
    },
}
