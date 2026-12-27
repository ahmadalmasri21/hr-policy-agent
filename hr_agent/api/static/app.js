// The demo page. Everything that comes from the API goes in as text, never as HTML.

const TEXT = {
  en: {
    title: "HR assistant",
    company: "Ghaf Digital Systems",
    who: "You are",
    try: "Try asking",
    send: "Send",
    placeholder: "Ask about your leave, your salary or a work rule",
    note: "Each message stands alone, earlier ones aren't remembered.",
    language: "العربية",
    hello: (name) => `Hello ${name}. I can look up your HR records, explain the work rules, and prepare leave requests and tickets.`,
    waiting: "Looking into it",
    upload: "Upload a medical certificate (PDF)",
    records: "Your HR records",
    handbook: "Handbook",
    article: "Art.",
    law: "UAE labour law",
    regulation: "Executive regulation",
    off: "The demo login is off. Set DEMO_LOGIN=true in .env and restart the API.",
    expired: "Your login has expired. Pick an employee again.",
    failed: "That didn't work, please try again later.",
    agents: { policy: "Work rules", hr_data: "HR records", actions: "Requests", document: "Certificates", other: "Assistant" },
    kinds: { leave_request: "Leave request", ticket: "HR ticket" },
    fields: {
      type: "Type", from: "From", to: "To", days: "Days", reason: "Reason", certificate: "Certificate",
      category: "Category", priority: "Priority", subject: "Subject", description: "Description",
    },
    leaveTypes: {
      ANNUAL: "Annual leave", SICK: "Sick leave", MATERNITY: "Maternity leave", PARENTAL: "Parental leave",
      BEREAVEMENT: "Bereavement leave", STUDY: "Study leave", HAJJ: "Hajj leave", UNPAID: "Unpaid leave",
    },
    categories: {
      payroll: "Payroll", leave: "Leave", documents: "Documents", benefits: "Benefits", visa: "Visa", other: "Other",
    },
    priorities: { low: "Low", normal: "Normal", high: "High" },
    confirm: "Confirm and submit",
    drop: "Don't submit",
    saved: "Submitted. Your reference is ",
    dropped: "Nothing was submitted.",
    examples: [
      "How many annual leave days do I have left?",
      "How is sick leave paid?",
      "What is my manager's salary?",
      "I need a salary certificate for my bank",
    ],
  },
  ar: {
    title: "مساعد الموارد البشرية",
    company: "غاف للأنظمة الرقمية",
    who: "أنت",
    try: "جرّب أن تسأل",
    send: "إرسال",
    placeholder: "اسأل عن إجازاتك أو راتبك أو قواعد العمل",
    note: "كل رسالة مستقلة، ولا يتذكر المساعد الرسائل السابقة.",
    language: "English",
    hello: (name) => `مرحباً ${name}. يمكنني الاطلاع على سجلاتك، وشرح قواعد العمل، وتجهيز طلبات الإجازة والتذاكر.`,
    waiting: "جارٍ البحث",
    upload: "رفع شهادة طبية (PDF)",
    records: "سجلاتك لدى الموارد البشرية",
    handbook: "دليل الموظف",
    article: "المادة",
    law: "قانون العمل الإماراتي",
    regulation: "اللائحة التنفيذية",
    off: "تسجيل الدخول التجريبي متوقف. أضف DEMO_LOGIN=true إلى ملف .env وأعد تشغيل الخادم.",
    expired: "انتهت صلاحية الدخول. اختر الموظف من جديد.",
    failed: "تعذّر إكمال الطلب، يرجى المحاولة لاحقاً.",
    agents: { policy: "قواعد العمل", hr_data: "سجلات الموظف", actions: "الطلبات", document: "الشهادات الطبية", other: "المساعد" },
    kinds: { leave_request: "طلب إجازة", ticket: "تذكرة موارد بشرية" },
    fields: {
      type: "النوع", from: "من", to: "إلى", days: "الأيام", reason: "السبب", certificate: "رقم الشهادة",
      category: "الفئة", priority: "الأولوية", subject: "الموضوع", description: "التفاصيل",
    },
    leaveTypes: {
      ANNUAL: "إجازة سنوية", SICK: "إجازة مرضية", MATERNITY: "إجازة وضع", PARENTAL: "إجازة والدية",
      BEREAVEMENT: "إجازة حداد", STUDY: "إجازة دراسية", HAJJ: "إجازة حج", UNPAID: "إجازة بدون راتب",
    },
    categories: {
      payroll: "الرواتب", leave: "الإجازات", documents: "المستندات", benefits: "المزايا", visa: "التأشيرات", other: "أخرى",
    },
    priorities: { low: "منخفضة", normal: "عادية", high: "عالية" },
    confirm: "تأكيد وإرسال",
    drop: "عدم الإرسال",
    saved: "تم الإرسال. رقم الطلب ",
    dropped: "لم يتم إرسال أي شيء.",
    examples: [
      "كم يوم إجازة سنوية باقي لي؟",
      "كيف تُدفع الإجازة المرضية؟",
      "كم راتب مديري؟",
      "أحتاج شهادة راتب للبنك",
    ],
  },
};

const $ = (id) => document.getElementById(id);

let language = "en";
let employees = [];
let current = null;   // the employee picked
let token = null;     // only kept here, so a reload logs out

// ---------- the API

async function call(path, options = {}) {
  const headers = { ...options.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    throw Object.assign(new Error(path), { status: response.status, detail });
  }
  return response.json();
}

function postJson(path, body) {
  return call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function explain(error, lang = language) {
  if (error.status === 401) return TEXT[lang].expired;
  if (error.status === 409) return error.detail;   // refused, and the API says why in this language
  return TEXT[lang].failed;
}

// ---------- building the page

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function addMessage(className, text, dir = "auto") {
  const node = make("div", `message ${className}`);
  node.dir = dir;
  node.append(make("p", "", text));
  $("chat").append(node);
  node.scrollIntoView({ block: "end" });
  return node;
}

function showPage() {
  const t = TEXT[language];
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
  for (const node of document.querySelectorAll("[data-text]")) node.textContent = t[node.dataset.text];
  document.title = t.title;
  $("text").placeholder = t.placeholder;
  $("text").setAttribute("aria-label", t.placeholder);
  $("language").textContent = t.language;
  $("language").lang = language === "ar" ? "en" : "ar";

  $("employees").replaceChildren(...employees.map(personRow));
  $("examples").replaceChildren(...t.examples.map((question) => {
    const button = make("button", "", question);
    button.type = "button";
    // only fills in the box, every question that's sent costs money
    button.onclick = () => { $("text").value = question; $("text").focus(); };
    return button;
  }));
}

function personRow(person) {
  const row = make("label", "person");
  const radio = make("input");
  radio.type = "radio";
  radio.name = "employee";
  radio.checked = person === current;
  radio.onchange = () => logIn(person);
  const words = make("div");
  words.append(make("b", "", person[`name_${language}`]), make("span", "", person[`job_title_${language}`]));
  row.append(radio, words);
  return row;
}

function showReply(reply) {
  const { answer, language: lang, citations } = reply.answer;
  const t = TEXT[lang];
  const node = addMessage("theirs", answer, lang === "ar" ? "rtl" : "ltr");
  node.lang = lang;
  node.prepend(make("span", "agent", t.agents[reply.agent]));

  if (citations.length) {
    const list = make("ul", "sources");
    const seen = new Set();
    for (const c of citations) {
      const name = sourceName(c, t);
      if (seen.has(name + c.quote)) continue;   // two tables are both "your HR records"
      seen.add(name + c.quote);
      const item = make("li");
      item.append(make("b", "", name));
      if (c.quote) item.append(make("q", "", c.quote));
      list.append(item);
    }
    node.append(list);
  }
  if (reply.disclaimer) node.append(make("p", "disclaimer", reply.disclaimer));
  if (reply.draft) node.append(draftCard(reply.draft, reply.draft_id, lang));
  return node;
}

function draftCard(draft, draftId, lang) {
  const t = TEXT[lang];
  const card = make("section", "draft");
  const list = make("dl");
  for (const [name, value] of draftFields(draft, lang)) {
    if (value === null) continue;
    const shown = make("dd");
    shown.append(make("bdi", "", String(value)));   // keeps English words in order inside Arabic
    list.append(make("dt", "", t.fields[name]), shown);
  }

  const yes = make("button", "yes", t.confirm);
  const no = make("button", "", t.drop);
  const buttons = make("div", "buttons");
  buttons.append(yes, no);
  const result = make("p", "result");
  result.role = "status";

  yes.onclick = async () => {
    yes.disabled = no.disabled = true;
    try {
      // only the id goes back, the server has kept the draft itself
      const receipt = await call(`/drafts/${draftId}/confirm?lang=${lang}`, { method: "POST" });
      result.replaceChildren(t.saved, make("bdi", "", receipt.reference));
      buttons.remove();
    } catch (error) {
      result.textContent = explain(error, lang);
      yes.disabled = no.disabled = false;   // trying again is safe, a draft is submitted once
    }
  };
  no.onclick = () => {
    result.textContent = t.dropped;
    buttons.remove();
  };

  card.append(make("h3", "", t.kinds[draft.kind]), list, buttons, result);
  return card;
}

function draftFields({ kind, request, days }, lang) {
  const t = TEXT[lang];
  if (kind === "ticket") {
    return [
      ["category", t.categories[request.category]],
      ["priority", t.priorities[request.priority]],
      ["subject", request.subject],
      ["description", request.description],
    ];
  }
  return [
    ["type", t.leaveTypes[request.leave_type]],
    ["from", showDate(request.start_date, lang)],
    ["to", showDate(request.end_date, lang)],
    ["days", days],
    ["reason", request.reason],
    ["certificate", request.document_ref],
  ];
}

function showDate(day, lang) {
  // without a time, JavaScript reads the date as UTC and can show the day before
  return new Date(`${day}T00:00`).toLocaleDateString(lang === "ar" ? "ar-AE-u-nu-latn" : "en-GB", {
    weekday: "long", day: "numeric", month: "long", year: "numeric",
  });
}

function sourceName(citation, t) {
  if (citation.source === "hr_database") return t.records;   // table names mean nothing to an employee
  // "Art. 29" and "Handbook 4.2", also in an Arabic answer
  const reference = citation.reference.replace(/^Art\./, t.article).replace(/^Handbook/, t.handbook);
  if (citation.source === "labour_law") return `${t.law}: ${reference}`;
  if (citation.source === "executive_regulation") return `${t.regulation}: ${reference}`;
  return reference;
}

// ---------- what the person does

async function logIn(person) {
  current = person;
  token = null;
  $("chat").replaceChildren();   // the next person mustn't see these answers
  allowSending(false);
  try {
    const login = await postJson("/demo/login", { employee_id: person.employee_id });
    if (current !== person) return;
    token = login.token;
    addMessage("theirs", TEXT[language].hello(person[`name_${language}`]));
    allowSending(true);
  } catch (error) {
    if (current === person) addMessage("theirs failed", explain(error));
  }
}

function send(event) {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || $("send").disabled) return;
  $("text").value = "";
  exchange(text, () => postJson("/ask", { text }));
}

function sendFile() {
  const file = $("file").files[0];
  if (!file) return;
  const body = new FormData();
  body.append("file", file);
  $("file").value = "";   // so the same file can be picked again
  exchange(file.name, () => call(`/certificates?lang=${language}`, { method: "POST", body }));
}

async function exchange(mine, request) {
  const asked = token;
  allowSending(false);
  addMessage("mine", mine);
  const waiting = addMessage("theirs waiting", TEXT[language].waiting);
  try {
    const reply = await request();
    if (asked === token) showReply(reply).scrollIntoView({ block: "nearest" });
  } catch (error) {
    if (asked === token) addMessage("theirs failed", explain(error));
  }
  waiting.remove();
  if (asked === token) allowSending(true);
}

function allowSending(yes) {
  $("send").disabled = $("upload").disabled = !yes;
}

$("ask").onsubmit = send;
$("upload").onclick = () => $("file").click();
$("file").onchange = sendFile;
$("text").onkeydown = (event) => {
  // isComposing: Enter also ends a word on some keyboards
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) send(event);
};
$("language").onclick = () => {
  language = language === "en" ? "ar" : "en";
  showPage();
};

async function start() {
  showPage();
  allowSending(false);
  try {
    employees = await call("/demo/employees");
  } catch (error) {
    addMessage("theirs failed", error.status === 404 ? TEXT[language].off : TEXT[language].failed);
    return;
  }
  await logIn(employees[0]);
  showPage();
}

start();
